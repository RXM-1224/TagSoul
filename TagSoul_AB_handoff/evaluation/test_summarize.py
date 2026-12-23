import csv
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from summarize import write_report, paired_summary

HERE=Path(__file__).parent


class EvaluationCheck(unittest.TestCase):
    def test_template_has_no_observed_result(self):
        with tempfile.TemporaryDirectory() as temp:
            args=Namespace(cases=HERE/'cases.jsonl', scores=HERE/'score_sheet.csv', output=Path(temp),
                           run_type='rehearsal', catalog_version='test')
            self.assertEqual(write_report(args),{})
            html=(args.output/'summary.html').read_text(encoding='utf8')
            self.assertIn('未采集',html)
            self.assertIn('0/9',html)
            self.assertNotIn('0.0%',html)

    def test_pair_and_live_separation(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)
            with (HERE/'score_sheet.csv').open(encoding='utf-8-sig') as f:
                fields=next(csv.reader(f))
            scores=out/'scores.csv'
            with scores.open('w',newline='',encoding='utf8') as f:
                w=csv.DictWriter(f,fields);w.writeheader()
                for group,error,mode in [('free_ai','1','rehearsal'),('constrained_ai','0','rehearsal'),('human_only','0','live')]:
                    w.writerow(dict(case_id='h2-04', group=group, run_type=mode, session_id=group, request_id='req',
                                    final_error=error, resolved='1', first_effective_reply_ms='512'))
            args=Namespace(cases=HERE/'cases.jsonl', scores=scores, output=out, run_type='rehearsal', catalog_version='test')
            data=write_report(args)
            self.assertEqual(len(data),2)
            self.assertIn('自由组独有错误 1',paired_summary(data,['h2-04']))
            self.assertNotIn(('h2-04','human_only'),data)
            summary=(out/'summary.csv').read_text(encoding='utf-8-sig')
            self.assertIn('1/1 (100.0%)',summary)
            self.assertIn('0/1 (0.0%)',summary)
            self.assertIn('0.51 s (n=1)',summary)

    def test_invalid_time_and_duplicates(self):
        from summarize import milliseconds, load_scores
        for value in ('nan','inf','-1'):
            with self.assertRaises(ValueError):
                milliseconds(value)
        with tempfile.TemporaryDirectory() as temp:
            f=Path(temp)/'duplicate.csv'
            with (HERE/'score_sheet.csv').open(encoding='utf-8-sig') as h:
                fields=next(csv.reader(h))
            with f.open('w',encoding='utf8',newline='') as h:
                w=csv.DictWriter(h,fields);w.writeheader()
                row=dict(case_id='h2-04',group='free_ai',run_type='rehearsal',session_id='s',request_id='r')
                w.writerows([row,row])
            with self.assertRaisesRegex(ValueError,'重复'):
                load_scores(f,{'h2-04'},'rehearsal')

