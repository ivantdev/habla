import math
import tempfile
from pathlib import Path
import unittest

import numpy as np

from detector import acoustic_features, DenseEncoder
from extract_detector_training import training_reference
from train_detector import paired_samples, predictions, summary, choose_threshold


class DetectorTest(unittest.TestCase):
    def setUp(self):
        self.a = {'unit':0,'expected':'B','observed':'P','posterior_score':4.,'score':2.,
                  'free_disagreement':True,'start_ms':10.,'end_ms':40.}
        self.b = {**self.a,'posterior_score':6.}

    def test_features_ignore_human_labels_times_and_identity(self):
        original = acoustic_features([self.a],[self.b])
        changed = {**self.a,'kind':'substitution','reference_observed':'Z',
                   'speaker':'x','l1':'Spanish','human_start_ms':99999,'human_end_ms':100000}
        self.assertEqual(original, acoustic_features([changed],[self.b]))
        self.assertNotEqual(original, acoustic_features([{**self.a,'posterior_score':12.}],[self.b]))

    def test_invalid_acoustic_abstains_and_reference_mismatch_fails(self):
        for b in [{**self.b,'score':math.nan},{**self.b,'start_ms':41.}]:
            self.assertEqual(acoustic_features([self.a],[b])[1],[False])
        for b in [{**self.b,'unit':1},{**self.b,'expected':'P'}]:
            with self.assertRaises(ValueError):acoustic_features([self.a],[b])
        with self.assertRaises(ValueError):acoustic_features([self.a],[])

    def test_missing_evidence_keeps_errors_in_recall_denominator(self):
        metadata = [{'kind':'substitution','speaker':'s','diagnostic_available':False} for _ in range(2)]
        rows = predictions(metadata,np.array([.9,.99]),[True,False],.8)
        result = summary(rows)
        self.assertEqual(result['detection']['recall'],.5)
        self.assertEqual(result['errors_not_evaluated'],1)
        self.assertEqual(result['evaluated_opportunities'],1)
        self.assertFalse(rows[1]['evaluated'])

    def test_threshold_needs_support_from_multiple_voices(self):
        protocol = {'target_precision':.7,'minimum_detections':20,'minimum_detection_speakers':3}
        rows = [{'score':.8,'kind':'substitution','speaker':'one','free_disagreement':True,'diagnostic_available':False} for _ in range(30)]
        self.assertIsNone(choose_threshold(rows,protocol)[0])
        for i,r in enumerate(rows):r['speaker']=str(i%3)
        self.assertEqual(choose_threshold(rows,protocol)[0],.8)

    def test_pairing_rejects_label_or_coverage_mismatch(self):
        a = {**self.a,'uid':'s/a','speaker':'s','l1':'fixture','kind':'correct'}
        with self.assertRaises(ValueError):paired_samples([a],[{**a,'kind':'deletion'}])
        with self.assertRaises(ValueError):paired_samples([a],[])

    def test_nonlinear_encoder_does_not_fit_validation_categories(self):
        rows,_=acoustic_features([self.a],[self.b])
        encoder=DenseEncoder()
        matrix=encoder.fit_transform(rows)
        validation=encoder.transform([{**rows[0],'phone':'UNSEEN'}])
        self.assertEqual(matrix.shape,(1,15))
        self.assertTrue(np.isnan(validation[0,0]))
        self.assertNotIn('UNSEEN',encoder.vocabulary['phone'])

    def test_all_invalid_does_not_select_a_threshold(self):
        rows=[{'kind':'substitution','score':.9,'speaker':'s','free_disagreement':False,'diagnostic_available':False}]
        threshold,metric,_=choose_threshold(rows,{'target_precision':.7})
        self.assertIsNone(threshold)
        self.assertEqual(metric['recall'],0)
        self.assertIsNone(metric['precision'])

    def test_training_reader_keeps_phone_labels_with_auxiliary_bounds_error(self):
        text = '''File type = "ooTextFile"
Object class = "TextGrid"

0
1
<exists>
2
"IntervalTier"
"phones"
0
1
1
0
1
"b,p,s"
"IntervalTier"
"IPA"
0
2
1
0
2
"p"
'''
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'example.TextGrid'
            path.write_text(text)
            units,note=training_reference(path)
        self.assertEqual(units[0]['expected'],'B')
        self.assertEqual(units[0]['kind'],'substitution')
        self.assertIsNotNone(note)


if __name__ == '__main__':unittest.main()
