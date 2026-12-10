import unittest
from unittest.mock import patch
import app

class SalePhotoTest(unittest.TestCase):
 def test_manifest_photos_for_real_sold_listings(self):
  self.assertGreaterEqual(len(app.SOLD_PHOTOS),25)
  for item,url in app.SOLD_PHOTOS.items():
   self.assertEqual(app.ebay_item_id('https://www.ebay.com/itm/'+item),item)
   self.assertEqual(app.ebay_photo_url(url),url)
  row={'url':'https://www.ebay.com/itm/327243626670?test=1','price':139.95}
  self.assertEqual(app.with_sale_photo(row)['photo_url'],app.SOLD_PHOTOS['327243626670'])
  self.assertNotIn('photo_url',row)
  self.assertNotIn('photo_url',app.with_sale_photo({'url':'https://www.ebay.com/itm/111111111111'}))

 def test_import_accepts_only_listing_with_ebay_image(self):
  image='https://i.ebayimg.com/images/g/M5gAAOSwNQ9j7qwH/s-l500.jpg'
  raw={'rule_id':'gm-bose','sold_date':'2026-09-01','status':'displayed','price':100,'url':'https://www.ebay.com/itm/Bose-Amp/123456789012','photo_url':image}
  self.assertEqual(app.normalize_comp(raw)['photo_url'],image)
  self.assertEqual(app.with_sale_photo(app.normalize_comp(raw))['photo_url'],image)
  self.assertNotIn('photo_url',app.normalize_comp({**raw,'url':'https://www.ebay.com/sch/i.html?item=123456789012'}))
  for bad in ('http://i.ebayimg.com/images/g/img123/s-l500.jpg','https://i.ebayimg.com.example.com/images/g/img123/s-l500.jpg','https://i.ebayimg.com@elsewhere.example/images/g/123abc/s-l500.jpg','https://i.ebayimg.com/images/g/img123/s-l500.svg'):
   self.assertNotIn('photo_url',app.normalize_comp({**raw,'photo_url':bad}))

if __name__=='__main__': unittest.main()
