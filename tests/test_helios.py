import tempfile
import unittest
from pathlib import Path
import pandas as pd
from helios import ROOT, load_log, clearing_price, evaluate

class TestHelios(unittest.TestCase):
    def test_log(self):
        d,bad=load_log(ROOT/'data/daylight_data.txt')
        self.assertEqual(len(d),3533)
        self.assertEqual(d.covered.sum(),18)
        self.assertEqual(bad,[1])
    def test_merit_order(self):
        self.assertEqual(clearing_price(800),40)
        self.assertEqual(clearing_price(801),80)
        self.assertEqual(clearing_price(1200),500)
    def test_evaluation_and_gate(self):
        # Invented values used ONLY as a unit test fixture.
        d=pd.DataFrame([dict(delivery_start='2026-01-02T12:00:00Z',gate_close='2026-01-01T15:00:00Z',issued_at='2026-01-01T14:00:00Z',da_cad_mwh=40,rt_cad_mwh=60,forecast_spread=10,baseline_spread=0)])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.csv';d.to_csv(path,index=False)
            self.assertEqual(evaluate(path,Path(tmp))['model']['net_pnl_cad'],18)
            d.issued_at=d.delivery_start;d.to_csv(path,index=False)
            with self.assertRaises(ValueError): evaluate(path,Path(tmp))
if __name__=='__main__': unittest.main()
