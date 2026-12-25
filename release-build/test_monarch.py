import importlib.util
import json
import unittest

import build
import monarch


class MonarchTests(unittest.TestCase):
    cart_lookup = (b'if type(Squad_EntityAt) == "function" and Squad_Count(cart) > 0 then\n'
                   b'            ce = Squad_EntityAt(cart, 0)')

    def test_cart_lookup_is_unique_and_leaves_other_code_alone(self):
        src = b'local ce = nil\n' + self.cart_lookup + b'\nend\nreturn ce'
        fixed = monarch.fix_cart_lookup(src)
        self.assertEqual(fixed, b'local ce = nil\n'
                         b'if type(Squad_GetFirstEntity) == "function" and Squad_Count(cart) > 0 then\n'
                         b'            ce = Squad_GetFirstEntity(cart)\nend\nreturn ce')
        for bad in (fixed, src + src, b""):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                monarch.fix_cart_lookup(bad)

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Install lupa for the Lua 5.3 test")
    def test_packed_entity_and_empty_cart(self):
        from lupa.lua53 import LuaRuntime

        lua = LuaRuntime()
        lookup = monarch.fix_cart_lookup(self.cart_lookup).decode()
        cart_entity = lua.execute("return function(cart)\nlocal ce = nil\n" + lookup +
                                  "\nend\nreturn ce\nend")
        lua.execute("function Squad_Count(cart) return #cart end")
        cart = lua.table_from([42])
        self.assertIsNone(cart_entity(cart))
        lua.execute("function Squad_GetFirstEntity(cart) assert(#cart > 0) return cart[1] end")
        self.assertIsNone(cart_entity(lua.table()))
        self.assertEqual(cart_entity(cart), 42)

    def test_revision(self):
        with self.assertRaisesRegex(ValueError, "Wrong dispatcher revision"):
            monarch.patch_script(b"unrecognized dispatcher")

    def test_declaration(self):
        pin = monarch.PATCH["dispatcher"]
        doc = dict(schema="garrison.civilizations/v1", owner=build.RECIPE["owner"], scripts=[pin])
        result = json.loads(monarch.patch_declaration(json.dumps(doc).encode()))
        doc["scripts"] = [dict(pin, sha256=monarch.PATCH["members"][pin["member"]])]
        self.assertEqual(result, doc)
        with self.assertRaisesRegex(ValueError, "Wrong script binding"):
            monarch.patch_declaration(json.dumps(result).encode())

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Install lupa for the Lua 5.3 test")
    def test_dominion_lookup(self):
        from lupa.lua53 import LuaRuntime

        lua = LuaRuntime()
        source = (build.HERE / "dominion.scar").read_text(encoding="utf-8")
        install = lua.execute("return function(resourceRace, squads)\n" + source + "\nend")
        race = build.RECIPE["owner"] + ":" + build.RECIPE["id"]
        squads = lua.table()
        install(race, squads)
        self.assertIsNone(lua.globals().Regicide_GetSquad)
        self.assertEqual(len(squads), 0)
        lua.execute("""
            function Regicide_GetSquad(race, kind) return race, kind end
            function BP_GetSquadBlueprint(name) return name end
        """)
        install(race, squads)
        lookup = lua.globals().Regicide_GetSquad
        monarch = "unit_king_1_mon"
        self.assertEqual(lookup(race, "king"), monarch)
        self.assertEqual(list(squads.values()), [monarch])
        for other in ("english", "other:" + build.RECIPE["id"], build.RECIPE["id"]):
            self.assertEqual(lookup(other, "king"), (other, "king"))
        self.assertEqual(lookup(race, "scout"), (race, "scout"))


if __name__ == "__main__":
    unittest.main()
