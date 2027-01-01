import unittest
from finance import Supplier,Customer,Policy,optimize
from dataclasses import replace

class Patch(unittest.TestCase):
    def setUp(self):
        self.p=Policy((Supplier("s","Supply",3,1,0,True,"alternate",500,5,0,0),),
            (Customer("c","Client",2,150,250),),((2,10000,True),),0,8,1000,1,4)
    def test_iterator(self):
        self.assertEqual(optimize(self.p,allowed=iter(["s"]))["order"],2)
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            optimize(replace(self.p,customers=self.p.customers*2))
