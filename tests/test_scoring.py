import unittest

from dealhunter import config, scoring
from dealhunter.demo_data import ITEMS


def search(name):
    return next(s for s in config.DEFAULT_SEARCHES if s["name"] == name)


def run(search_name, cfg=None):
    cfg = cfg or config.load("/nonexistent")
    s = search(search_name)
    out = [scoring.evaluate(i, s, cfg) for i in ITEMS]
    return {d.item_id.split("|")[1]: d for d in out if d}


class ScoringTests(unittest.TestCase):
    def test_p40_filters(self):
        got = run("Tesla P40 24GB")
        self.assertEqual(set(got), {"1001", "1002"})      # cheap + fan-fitted card
        self.assertEqual(got["1001"].rating, "GREAT")
        self.assertEqual(got["1002"].rating, "FAIR")      # $345 + $12.50 ship
        self.assertAlmostEqual(got["1002"].total, 357.5)

    def test_p40_rejections(self):
        got = run("Tesla P40 24GB")
        self.assertNotIn("1003", got)   # over $400
        self.assertNotIn("1004", got)   # for parts
        self.assertNotIn("1005", got)   # P4, not P40
        self.assertNotIn("1006", got)   # seller feedback 94%
        self.assertNotIn("1007", got)   # ships from China

    def test_missing_24gb_is_flagged(self):
        cfg = config.load("/nonexistent")
        item = dict(ITEMS[0], title="Tesla P40 GPU accelerator")
        d = scoring.evaluate(item, search("Tesla P40 24GB"), cfg)
        self.assertTrue(any("24GB" in f for f in d.flags))

    def test_workstation_ram_flags(self):
        z440 = run("HP Z440")
        self.assertEqual(set(z440), {"1008", "1009"})
        self.assertFalse(any("RAM" in f for f in z440["1008"].flags))      # 64GB stated
        self.assertFalse(any("RAM" in f for f in z440["1009"].flags))      # 16GB meets the new floor
        d = scoring.evaluate(dict(ITEMS[8], title="HP Z440 Workstation E5-1620 v4 8GB RAM"),
                             search("HP Z440"), config.load("/nonexistent"))
        self.assertTrue(any("only 8GB" in f for f in d.flags))

    def test_ram_not_stated_and_auction(self):
        z640 = run("HP Z640")
        d = z640["1011"]
        self.assertTrue(any("RAM not stated" in f for f in d.flags))
        self.assertTrue(any("auction" in f for f in d.flags))

    def test_auctions_can_be_turned_off(self):
        cfg = config.load("/nonexistent")
        cfg["include_auctions"] = False
        self.assertEqual(run("HP Z640", cfg), {})

    def test_t7820_within_max(self):
        got = run("Dell Precision T7820")
        self.assertEqual(set(got), {"1012"})

    def test_parse_ram(self):
        self.assertEqual(scoring.parse_ram_gb("Dell T7810 128GB RAM 1TB SSD"), 128)
        self.assertEqual(scoring.parse_ram_gb("HP Z440 64GB DDR4 512GB SSD"), 64)
        self.assertIsNone(scoring.parse_ram_gb("HP Z440 512GB SSD"))


class PartsTests(unittest.TestCase):
    def test_parts_searches_find_the_right_listings(self):
        self.assertEqual(set(run("P40 EPS power adapter")), {"1013"})
        self.assertEqual(set(run("P40 blower fan kit")), {"1014"})      # "for parts" one is rejected
        self.assertEqual(set(run("Cheap display card")), {"1015"})

    def test_part_notes_and_spec(self):
        d = run("P40 EPS power adapter")["1013"]
        self.assertEqual(d.rating, "GREAT")
        self.assertTrue(any("direction" in f for f in d.flags))
        self.assertGreaterEqual(d.spec, 90)

    def test_workstation_flag_mentions_psu_and_bios(self):
        d = run("HP Z440")["1009"]
        self.assertTrue(any("PSU wattage" in f and "4G" in f for f in d.flags))


class OtherGpuTests(unittest.TestCase):
    def test_m40_and_p100_filters(self):
        self.assertEqual(set(run("Tesla M40 24GB")), {"1017"})        # 12GB variant rejected
        self.assertEqual(set(run("Tesla P100 16GB")), {"1019"})       # SXM2 rejected

    def test_p100_spec_is_below_a_24gb_card(self):
        m40 = run("Tesla M40 24GB")["1017"]
        p100 = run("Tesla P100 16GB")["1019"]
        self.assertGreater(m40.spec, p100.spec)
        self.assertTrue(any("24GB is ideal" in n for n in p100.spec_notes))
        self.assertTrue(any("slower" in f for f in m40.flags))

    def test_p40_search_ignores_other_cards(self):
        self.assertTrue({"1017", "1019"}.isdisjoint(run("Tesla P40 24GB")))


class NewDefaultsMergeTests(unittest.TestCase):
    def _load(self, saved):
        import json, tempfile, pathlib
        p = pathlib.Path(tempfile.mkdtemp()) / "c.json"
        p.write_text(json.dumps(saved))
        return config.load(p)

    def test_old_config_gets_new_searches_once(self):
        old = [s for s in config.DEFAULT_SEARCHES if s["name"] in config._ORIGINAL_DEFAULTS]
        cfg = self._load({"searches": old})
        names = [s["name"] for s in cfg["searches"]]
        self.assertIn("Cheap display card", names)
        self.assertEqual(len(names), len(set(names)))

    def test_deleted_search_stays_deleted(self):
        cfg = self._load({"searches": [s for s in config.DEFAULT_SEARCHES if s["name"] != "HP Z640"
                                       and s["kind"] != "part"]})
        names = [s["name"] for s in cfg["searches"]]
        self.assertNotIn("HP Z640", names)
        cfg["known_defaults"] = sorted(config._ORIGINAL_DEFAULTS + ["P40 EPS power adapter", "P40 blower fan kit", "Cheap display card"])
        cfg["searches"] = [s for s in cfg["searches"] if s["name"] != "Cheap display card"]
        import json, tempfile, pathlib
        p = pathlib.Path(tempfile.mkdtemp()) / "c.json"
        p.write_text(json.dumps(cfg))
        again = config.load(p)
        self.assertNotIn("Cheap display card", [s["name"] for s in again["searches"]])


if __name__ == "__main__":
    unittest.main()


class SpecMatchTests(unittest.TestCase):
    def test_ideal_workstation_scores_high(self):
        pct, _ = scoring.spec_match("Dell T7820 Gold 6130 32GB ECC 950W PSU 1TB SSD", "workstation")
        self.assertGreaterEqual(pct, 90)

    def test_bare_workstation_scores_low(self):
        pct, _ = scoring.spec_match("HP Z640 dual Xeon no RAM no HDD", "workstation")
        self.assertLess(pct, 50)

    def test_unstated_specs_get_partial_credit(self):
        pct, notes = scoring.spec_match("Tesla P40", "gpu")
        self.assertEqual(pct, 40)
        self.assertTrue(any("not stated" in n for n in notes))

    def test_gpu_with_everything(self):
        pct, _ = scoring.spec_match("Tesla P40 24GB tested with blower fan", "gpu")
        self.assertEqual(pct, 100)


class ValueTests(unittest.TestCase):
    def test_price_points_anchors(self):
        self.assertGreaterEqual(scoring.price_points(300, 300, 400), 85)
        self.assertEqual(scoring.price_points(400, 300, 400), 0)
        self.assertGreater(scoring.price_points(200, 300, 400), scoring.price_points(300, 300, 400))

    def test_value_is_the_average(self):
        self.assertEqual(scoring.combined_value(90, 70), 80)

    def test_cheap_but_bare_beats_nothing_but_loses_to_complete(self):
        bare = scoring.combined_value(scoring.price_points(284, 450, 700), 38)
        full = scoring.combined_value(scoring.price_points(489, 450, 700), 88)
        self.assertLess(bare, full)


class AlertPickTests(unittest.TestCase):
    def test_caps_and_prefers_best_value(self):
        from dealhunter import engine
        cfg = {"alert_max_per_scan": 2, "alert_min_value": 60}
        deals = []
        for i, v in enumerate([90, 40, 75, 70, 10]):
            d = scoring.Deal(str(i), "S", "t", 1, 0, 1, "u", "s", 99, 1, "US", "Used", [], "", "FAIR", 0, [])
            d.value = v
            deals.append(d)
        picks = engine.pick_alerts(cfg, deals)
        self.assertEqual([d.value for d in picks], [90, 75])

    def test_great_always_qualifies(self):
        from dealhunter import engine
        d = scoring.Deal("1", "S", "t", 1, 0, 1, "u", "s", 99, 1, "US", "Used", [], "", "GREAT", 0, [])
        d.value = 10
        self.assertEqual(engine.pick_alerts({"alert_min_value": 60}, [d]), [d])


class EngineStopTests(unittest.TestCase):
    def test_cancel_stops_before_next_search_and_sends_nothing(self):
        from dealhunter import engine, ebay
        calls = []

        class Client(ebay.DemoClient):
            def search(self, q, mx, c):
                calls.append(q)
                return super().search(q, mx, c)
        stop = {"now": False}

        def cancel():
            return stop["now"]
        lines = []

        def log(m):
            lines.append(m)
            if "kept" in m:
                stop["now"] = True          # press Stop after the first search finishes
        cfg = config.load("/nonexistent")
        res = engine.run_scan(cfg, Client(), alerts=False, log=log, cancel=cancel)
        self.assertTrue(res.cancelled)
        self.assertEqual(len(calls), 1)
        self.assertTrue(any("Stopped by you" in l for l in lines))

    def test_log_explains_what_was_dropped(self):
        from dealhunter import engine, ebay
        lines = []
        engine.run_scan(config.load("/nonexistent"), ebay.DemoClient(), alerts=False, log=lines.append)
        self.assertTrue(any("dropped:" in l and "junk word" in l for l in lines))
