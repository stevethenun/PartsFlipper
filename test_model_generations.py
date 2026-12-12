"""Generation buckets affect broad research only; they never prove part compatibility."""
import unittest

import model_generations as gen


class ResearchYearBucketsTests(unittest.TestCase):
    def test_all_entries_shorter_than_or_equal_to_ten_model_years(self):
        self.assertGreater(len(gen.table()), 100)
        for model, rows in gen.table().items():
            for start, end, *_ in rows:
                self.assertLessEqual(end - start + 1, 10, (model, start, end))

    def test_silverado_2003_refresh_and_unresolved_2007_transition(self):
        model = ('CHEVROLET', 'SILVERADO 1500')
        self.assertEqual(gen.generation(2002, *model), ('1999-2002', '1999-2002'))
        self.assertEqual(gen.generation(2003, *model), ('2003-2006', '2003-2006'))
        self.assertEqual(gen.generation(2004, *model), ('2003-2006', '2003-2006'))
        self.assertEqual(gen.generation_info(2003, *model)[1], 'source-anchored')
        self.assertEqual(gen.generation(2007, *model), ('2007', '2007'))

    def test_ford_van_names_and_2008_refresh(self):
        for name in ('E-350 ECONOLINE CLUB WAGON', 'E-350 SUPER DUTY', 'E-350 CUTAWAY'):
            self.assertEqual(gen.identity({'make':'Ford','model':name,'year':2008}), ('FORD', 'E-350'))
        model=('FORD','E-350')
        self.assertEqual(gen.generation(2007, *model)[0], '2003-2007')
        self.assertEqual(gen.generation(2008, *model)[0], '2008-2014')
        self.assertEqual(gen.generation(2021, *model)[0], '2021-2026')

    def test_gm_van_classes_remain_separate_at_the_2003_boundary(self):
        for make, base in (('CHEVROLET', 'EXPRESS'), ('GMC', 'SAVANA')):
            for weight in ('1500','2500','3500'):
                raw={'make':make,'model':base+' '+weight+' VAN','year':2003}
                decoded={'make':make,'model':base,'series':weight+' (1 Ton)', 'year':2003}
                model=gen.identity(raw,decoded)
                self.assertEqual(model,(make,base+' '+weight))
                self.assertEqual(gen.generation(2002,*model)[0], '1996-2002')
                self.assertEqual(gen.generation(2003,*model)[0], '2003-2009')
                self.assertEqual(gen.generation_info(2003,*model)[1], 'source-anchored')
                self.assertEqual(gen.generation_info(2010,*model)[1], 'research-bucket')

if __name__=='__main__':
    unittest.main()
