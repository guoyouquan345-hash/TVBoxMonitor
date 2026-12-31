import unittest
from core.checker import validate_tvbox_config,find_declared_dependencies,is_http_url
class CheckerTests(unittest.TestCase):
    def test_valid_sites(self):
        ok,_,c=validate_tvbox_config({"sites":[{"key":"demo","name":"Demo","api":"https://example.com"}]})
        self.assertTrue(ok); self.assertEqual(c["sites"],1)
    def test_reject_list(self): self.assertFalse(validate_tvbox_config([])[0])
    def test_reject_bad_sites(self): self.assertFalse(validate_tvbox_config({"sites":"bad"})[0])
    def test_dependencies(self):
        self.assertEqual(find_declared_dependencies({"spider":"https://example.com/a.jar"}),["https://example.com/a.jar"])
    def test_url(self):
        self.assertTrue(is_http_url("https://example.com")); self.assertFalse(is_http_url("file:///etc/passwd"))
if __name__=="__main__": unittest.main()
