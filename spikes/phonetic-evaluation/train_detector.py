"""Entrena solo un detector CPU; calibra sin el hablante de validación evaluado."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import time
import warnings

import numpy as np

from detector import acoustic_features, DenseEncoder, FEATURE_VERSION
from metrics import counts, select_threshold, speaker_bootstrap
from smoke import sha256


HERE=Path(__file__).resolve().parent


def paired_samples(a_rows,b_rows):
    groups=[defaultdict(list),defaultdict(list)]
    for rows,group in zip((a_rows,b_rows),groups,strict=True):
        for row in rows:
            group[row['uid']].append(row)
    if groups[0].keys()!=groups[1].keys():
        raise ValueError('Enunciados incompletos')
    features,metadata,eligibility=[],[],[]
    for uid in sorted(groups[0]):
        aa,bb=(sorted(g[uid],key=lambda r:r['unit']) for g in groups)
        for a,b in zip(aa,bb,strict=True):
            if any(a[k]!=b[k] for k in ('uid','unit','speaker','l1','kind','expected')):
                raise ValueError('Etiquetas/cobertura incompatibles')
        fx,usable=acoustic_features(aa,bb)
        features.extend(fx);eligibility.extend(usable)
        metadata.extend({**{k:r[k] for k in ('uid','unit','speaker','l1','kind','expected')},'diagnostic_available':False} for r in aa)
    return features,metadata,np.array(eligibility,dtype=bool)


def choose_threshold(rows,protocol):
    if not any(r['free_disagreement'] for r in rows):
        return None,counts([{**r,'score':-1.} for r in rows],0.),[]
    _,_,curve=select_threshold(rows,gated=True,target_precision=protocol['target_precision'])
    supported=[p for p in curve if p['detections']>=protocol['minimum_detections']]
    feasible=[p for p in supported if p['precision']>=protocol['target_precision']]
    ordered=sorted(feasible,key=lambda p:(p['recall'],p['precision']),reverse=True) if feasible else sorted(supported,key=lambda p:(p['precision'],p['recall']),reverse=True)
    for point in ordered:
        speakers={r['speaker'] for r in rows if r['free_disagreement'] and r['score']>=point['threshold']}
        if len(speakers)>=protocol['minimum_detection_speakers']:
            return point['threshold'],counts(rows,point['threshold'],gated=True),curve
    return None,counts([{**r,'score':-1.} for r in rows],0.),curve


def predictions(metadata,values,eligible,threshold):
    return [{**r,'raw_detector_score':float(v),'score':float(v-threshold) if ok and threshold is not None else -1.,
             'evaluated':bool(ok and threshold is not None),'free_disagreement':bool(ok)}
            for r,v,ok in zip(metadata,values,eligible,strict=True)]


def summary(rows):
    return {'detection':counts(rows,0.),'bootstrap_95':speaker_bootstrap(rows,0.),
            'opportunities':len(rows),'evaluated_opportunities':sum(r['evaluated'] for r in rows),
            'errors_not_evaluated':sum(not r['evaluated'] and r['kind']!='correct' for r in rows)}


def main():
    started_total=time.perf_counter()
    import joblib
    import sklearn
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import HistGradientBoostingClassifier
    from threadpoolctl import threadpool_limits

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--training',type=Path,default=Path('data/apr/runs/detector-training-features-v1'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--protocol',type=Path,default=HERE/'detector_protocol.json')
    parser.add_argument('--calibration-target',type=float,choices=(.7,.8,.9))
    args=parser.parse_args()
    if args.output.exists():parser.error('--output debe ser nuevo')
    protocol=json.loads(args.protocol.read_text())
    if args.calibration_target is not None:
        protocol={**protocol,'target_precision':args.calibration_target,
                  'id':protocol['id']+f'-p{round(args.calibration_target*100)}',
                  'tolerance_study':'Exploratory stricter threshold after observing p70; official detection goal remains .70'}
    nonlinear=protocol.get('family')=='hist_gradient_boosting'
    split=json.loads((HERE/'protocol.json').read_text())
    training_report=json.loads((args.training/'report.json').read_text())
    if training_report['protocol_sha256'] != sha256(HERE/'protocol.json'):
        raise ValueError('Protocolo de entrenamiento incompatible')
    if training_report['failures'] or set(training_report['training_speakers'])!=set(split['speakers']['train']):
        raise ValueError('Resolver fallos/partición antes de entrenar')
    def read(path):return [json.loads(l) for l in path.read_text().splitlines()]
    for key,digest in training_report['units_sha256'].items():
        if sha256(args.training/(key+'-units.jsonl'))!=digest:raise ValueError('Datos de entrenamiento modificados')
    tx,tm,te=paired_samples(read(args.training/'w2v2-base-units.jsonl'),read(args.training/'xeus-units.jsonl'))
    val_paths={'w2v2-base':Path('data/apr/runs/gop-validation-v2'),'xeus':Path('data/apr/runs/xeus-validation-v1')}
    val_sources = {}
    for key,folder in val_paths.items():
        source=json.loads((folder/'report.json').read_text())
        if source['model']!=training_report['models'][key] or source['failures'] or source['protocol_sha256'] != sha256(HERE/'protocol.json'):
            raise ValueError('Modelos/cobertura de validación incompatibles')
        val_sources[key] = {r['uid']:{k:r[k] for k in ('audio_sha256','annotation_sha256','expected_phones')}
                            for r in json.loads((folder/'utterances.json').read_text())}
    if val_sources['w2v2-base'] != val_sources['xeus'] or len(val_sources['w2v2-base']) != 900:
        raise ValueError('Audios/anotaciones de validación incompatibles')
    vx,vm,ve=paired_samples(read(val_paths['w2v2-base']/'units.jsonl'),read(val_paths['xeus']/'units.jsonl'))
    if {r['speaker'] for r in tm}!=set(split['speakers']['train']) or {r['speaker'] for r in vm}!=set(split['speakers']['validation']):
        raise ValueError('Particiones incompatibles')
    vectorizer=DenseEncoder() if nonlinear else DictVectorizer(sparse=True)
    x=vectorizer.fit_transform([f for f,ok in zip(tx,te,strict=True) if ok])
    y=np.array([r['kind']!='correct' for r,ok in zip(tm,te,strict=True) if ok])
    validation=vectorizer.transform(vx)
    candidates,fit_times={},{}
    with threadpool_limits(limits=4):
        for c in protocol['max_leaf_nodes'] if nonlinear else protocol['regularization_C']:
            started=time.perf_counter()
            model=(HistGradientBoostingClassifier(max_leaf_nodes=c, max_iter=protocol['max_iter'],
                    learning_rate=protocol['learning_rate'],l2_regularization=protocol['l2_regularization'],
                    min_samples_leaf=protocol['min_samples_leaf'],early_stopping=False,class_weight='balanced',
                    categorical_features=[True]*len(vectorizer.categories)+[False]*len(vectorizer.numeric),random_state=20261205)
                   if nonlinear else LogisticRegression(C=c,class_weight='balanced',max_iter=500,random_state=20261205))
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always', ConvergenceWarning)
                model.fit(x,y)
            if any(issubclass(w.category, ConvergenceWarning) for w in caught):
                raise ValueError(f'El ajuste C={c} no convergió; no publicar un perfil')
            candidates[str(c)]=(model,model.predict_proba(validation)[:,1])
            fit_times[str(c)]={'seconds':time.perf_counter()-started,'iterations':int(model.n_iter_) if nonlinear else model.n_iter_.tolist()}
            print(f'Parámetro={c}: {fit_times[str(c)]}',flush=True)
    def select(indices):
        options=[]
        for c,(model,values) in candidates.items():
            rows=[{**vm[i],'score':float(values[i]),'free_disagreement':bool(ve[i])} for i in indices]
            threshold,metric,curve=choose_threshold(rows,protocol)
            p=metric['precision']
            rank=(p is not None and p>=protocol['target_precision'],metric['recall'] if p is not None and p>=protocol['target_precision'] else p or -1.,p or -1.,-float(c))
            options.append((rank,c,threshold,metric,curve))
        return max(options,key=lambda option:option[0])
    folds,held_out={},[]
    for speaker in split['speakers']['validation']:
        calibration=[i for i,r in enumerate(vm) if r['speaker']!=speaker]
        predicted=[i for i,r in enumerate(vm) if r['speaker']==speaker]
        _,c,threshold,metric,_=select(calibration)
        values=candidates[c][1]
        held_out.extend(predictions([vm[i] for i in predicted],values[predicted],ve[predicted],threshold))
        folds[speaker]={'parameter':c,'threshold':threshold,'calibration_speakers':sorted({vm[i]['speaker'] for i in calibration}),'calibration_counts':metric}
    _,c,threshold,metric,curve=select(range(len(vm)))
    in_sample=predictions(vm,candidates[c][1],ve,threshold)
    args.output.mkdir(parents=True)
    joblib.dump({'vectorizer':vectorizer,'model':candidates[c][0]},args.output/'detector.joblib')
    held_out_summary=summary(held_out)
    meets_precision=held_out_summary['detection']['goal_met']
    improves_recall=held_out_summary['detection']['recall'] > 227/4373
    report={'purpose':'light_detector_validation_not_final_test_or_pedagogical_acceptance','date':datetime.now(timezone.utc).isoformat(),
            'command':[sys.executable,*sys.argv],'protocol':protocol,'protocol_sha256':sha256(args.protocol),
            'training_speakers':sorted({r['speaker'] for r in tm}),'training_utterances':training_report['utterances'],
            'training_opportunities':len(tm),'training_excluded_invalid_acoustic':int((~te).sum()),'feature_count':x.shape[1],
            'fit_times':fit_times,'selected_parameter':c,'threshold':threshold,'in_sample':summary(in_sample),'held_out':held_out_summary,'folds':folds,
            'adoption_checks':{'excluded_voice_precision_ge_70':meets_precision,'excluded_voice_recall_beats_baseline':improves_recall,
                               'eligible_for_demo_adoption':bool(meets_precision and improves_recall)},
            'hardware':{'device':'cpu','platform':platform.platform(),'logical_cpu_count':os.cpu_count(),'fit_threads':4},
            'elapsed_seconds_fit_selection_and_reporting':time.perf_counter()-started_total,
            'packages':{'numpy':np.__version__,'scikit-learn':sklearn.__version__,'joblib':joblib.__version__},
            'by_l1':{l1:summary([r for r in held_out if r['l1']==l1]) for l1 in sorted({r['l1'] for r in vm})},
            'source_training_report_sha256':sha256(args.training/'report.json'),
            'source_validation_hashes':{k:{n:sha256(v/n) for n in ('report.json','units.jsonl','utterances.json')} for k,v in val_paths.items()},
            'source_hashes':{n:sha256(HERE/n) for n in ('detector.py','train_detector.py','metrics.py')},
            'weights_sha256':sha256(args.output/'detector.joblib'),'models':training_report['models']}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (args.output/'global-pr.json').write_text(json.dumps(curve,indent=2)+'\n')
    (args.output/'held-out.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in held_out))
    profile={'feature_version':FEATURE_VERSION,'method':protocol.get('family','logistic_regression')+'_frozen_APR','models':training_report['models'],
             'threshold':threshold,'selected_parameter':c,'weights_sha256':report['weights_sha256'],
             'calibration_version':protocol['id'],'source_report_sha256':sha256(args.output/'report.json'),
             'eligible_for_demo_adoption':report['adoption_checks']['eligible_for_demo_adoption'],
             'status':'experimental_requires_anchor_pedagogical_validation'}
    (args.output/'profile.json').write_text(json.dumps(profile,indent=2)+'\n')
    print(json.dumps({'training_samples':len(tm),'feature_count':x.shape[1],'fit_times':fit_times,'in_sample':report['in_sample'],'held_out':report['held_out']},indent=2))


if __name__=='__main__':main()
