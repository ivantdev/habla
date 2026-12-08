"""Características acústicas para un detector ligero sobre dos APR congelados."""

import math
from collections import Counter

import numpy as np

from committee import hypothesis, interval_gap


FEATURE_VERSION = 'gop-two-models-v1'


class DenseEncoder:
    """Categorías aprendidas solo de entrenamiento; desconocidas → ausente."""
    categories = ('phone', 'previous', 'next', 'base_observed', 'xeus_observed')

    def fit_transform(self, rows):
        self.numeric = sorted(k for k,v in rows[0].items() if isinstance(v, (int,float)) and '@' not in k)
        self.vocabulary = {key:{value:i for i,(value,_) in enumerate(Counter(r[key] for r in rows).most_common(254))}
                           for key in self.categories}
        return self.transform(rows)

    def transform(self, rows):
        return np.asarray([[self.vocabulary[k].get(r[k],np.nan) for k in self.categories] +
                           [r.get(k,np.nan) for k in self.numeric] for r in rows],dtype=float)


def acoustic_features(base, xeus):
    if len(base) != len(xeus) or not base:
        raise ValueError('Se requieren todas las oportunidades de ambos motores')
    output, usable = [], []
    for i,(a,b) in enumerate(zip(base,xeus,strict=True)):
        if a['unit'] != i or b['unit'] != i or a['expected'] != b['expected']:
            raise ValueError('Oportunidades incompatibles')
        phone = a['expected']
        f={'phone':phone, 'previous':base[i-1]['expected'] if i else '<start>',
           'next':base[i+1]['expected'] if i+1<len(base) else '<end>'}
        valid = all(math.isfinite(r[k]) for r in (a,b) for k in ('posterior_score','score','start_ms','end_ms'))
        valid = valid and all(0 <= r['start_ms'] < r['end_ms'] for r in (a,b))
        for key,row in [('base',a),('xeus',b)]:
            alt=hypothesis(row['observed'])
            observed=' '.join(alt) if alt is not None else '<unmapped>'
            f[key+'_observed']=observed
            f[key+'_contrast']=phone+':'+observed
            if valid:
                numbers={'posterior':min(max(row['posterior_score'],0),40)/10,
                         'ratio':min(max(row['score'],0),40)/10,
                         'span':math.log1p(row['end_ms']-row['start_ms'])/5,
                         'disagrees':float(row['free_disagreement'])}
                for name,value in numbers.items():
                    f[key+'_'+name]=value
                    f[key+'_'+name+'@'+phone]=value
        if valid:
            f['interval_gap']=min(interval_gap(a,b),1000)/1000
            f['same_alternative']=float(hypothesis(a['observed'])==hypothesis(b['observed']) and hypothesis(a['observed']) is not None)
        output.append(f)
        usable.append(valid)
    return output, usable
