import unittest
import pandas as pd
from ieso_prices import join_prices

class TestPriceJoin(unittest.TestCase):
    def test_complete_intervals_only(self):
        t=pd.date_range('2026-11-01T05:00Z',periods=2,freq='h')
        da=pd.DataFrame({'Interval Start':t,'Interval End':t+pd.Timedelta(hours=1),'Location':'TORONTO','LMP':[30,40]})
        t=pd.date_range(t[0],periods=23,freq='5min')
        rt=pd.DataFrame({'Interval Start':t,'Interval End':t+pd.Timedelta(minutes=5),'Location':'TORONTO','LMP':50})
        prices,audit=join_prices(da,rt)
        self.assertEqual(len(prices),1)
        self.assertEqual(prices.rt_cad_mwh.iloc[0],50)
        self.assertEqual(audit['rt_incomplete_hours'],1)
        with self.assertRaises(ValueError):
            join_prices(da,pd.concat([rt,rt.iloc[[0]]]))
