import json
import unittest
from unittest.mock import patch

import server


class EventParserTests(unittest.TestCase):
    def test_exact_month_range_beats_all_ages(self):
        low, high, _, _ = server.age_range("Drop in babyrytmik 3-7 måneder", "Alle aldre")
        self.assertEqual((low, high), (3, 7))
        low, high, _, _ = server.age_range("Babysalmesang", "0 - 1 år", "Børn i alderen 0-12 måneder")
        self.assertEqual((low, high), (0, 12))

    def test_recommendation_is_not_lost_after_normalisation(self):
        self.assertEqual(server.age_range("BABYDANS", "0–24 months", "Bedst fra 3 mdr. og op.")[:2], (3, 24))
        self.assertEqual(server.age_range("Exhibition", "All ages")[:2], (0, None))
        self.assertEqual(server.age_range("Theatre", "All ages", "Alder: Fra 7 år")[:2], (84, None))
        self.assertEqual(server.age_range("Spil for 6-9 årige og 10+ årige", "All ages")[:2], (72, None))

    def test_times_support_multiple_performances_without_inventing_ends(self):
        self.assertEqual(server.times("Kl. 09:30, 10.45"), [("09:30", None), ("10:45", None)])
        self.assertEqual(server.times("Kl. 10-16.30"), [("10:00", "16:30")])
        self.assertEqual(server.times("Kl. Hele dagen"), [(None, None)])

    def test_exact_municipal_dates_not_series_start(self):
        settings = {"eventCalendar": {"1": {
            "event_defaults": {"place": "Osramhuset", "price_value": "Gratis"},
            "event_occurrences": {"2026-11-18": [{"date": {"hour_start": "10:00", "hour_end": "13:00"}}]}
        }}}
        html = f"""<script data-drupal-selector="drupal-settings-json">{json.dumps(settings)}</script>
        <div class="card-grid-item" data-node-id="1"><a href="/det-sker/play">
        <h3>Play</h3></a></div>"""
        with patch.object(server, "fetch", return_value=html):
            records, warnings = server.kk_catalog()
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["date"], records[0]["start"]), ("2026-11-18", "10:00"))
        self.assertEqual(warnings, [])

    def test_single_event_card_date(self):
        html = """<script data-drupal-selector="drupal-settings-json">
        {"eventCalendar":{"1":{"event_defaults":{"place":"Hall"},"event_occurrences":[]}}}
        </script><div class="card-grid-item" data-node-id="1"><a href="/det-sker/play">
        <h3>Play</h3><div class="date-text">Lør. 21. nov. 2026 Kl. 10 - 12</div></a></div>"""
        with patch.object(server, "fetch", return_value=html):
            records, _ = server.kk_catalog()
        self.assertEqual((records[0]["date"], records[0]["end"]), ("2026-11-21", "12:00"))

    def test_bib_performances_and_age(self):
        html = """<a href="/events/baby"><div><div>Kl. 10:00 - 10:45</div>
        <h2>Baby</h2><span>Kristkirken<img>Barsel<img>0 - 1 år</span></div></a>
        <a href="/events/baby"><div><div>Kl. 11:00 - 11:45</div>
        <h2>Baby</h2><span>Kristkirken<img>Barsel<img>0 - 1 år</span></div></a>"""
        with patch.object(server, "fetch", return_value=html):
            records = server.bib_records("2026-11-18")
        self.assertEqual([r["start"] for r in records], ["10:00", "11:00"])
        self.assertEqual(records[0]["venue"], "Kristkirken")
        self.assertEqual(records[0]["ageMax"], 12)

    def test_changed_markup_is_an_error_not_an_empty_day(self):
        with patch.object(server, "fetch", return_value="<h1>New calendar</h1>"):
            with self.assertRaises(ValueError):
                server.bib_records("2026-11-18")
            with self.assertRaises(ValueError):
                server.kk_catalog()

    def test_structured_list_names_and_cancellation(self):
        detail = {"@type": "Event", "location": {"name": ["Hall", "Room"], "address": {"streetAddress": "Street 1"}},
                  "eventStatus": "https://schema.org/EventCancelled", "description": ""}
        html = f'<script type="application/ld+json">{json.dumps(detail)}</script>'
        item = server.base_event("Test", server.BIB + "/events/test", "", "Børn i byen")
        with patch.object(server, "fetch", return_value=html):
            result = server.enrich(item)
        self.assertEqual(result["venue"], "Hall / Room")
        self.assertTrue(result["cancelled"])

    def test_failed_refresh_does_not_replace_successful_snapshot(self):
        saved = {"days": {"2026-11-18": {"events": [{"title": "Already saved"}]}}}
        with patch.object(server, "kk_catalog", side_effect=ValueError("offline")), \
             patch.object(server, "bib_records", side_effect=ValueError("offline")), \
             patch.object(server, "snapshot", return_value=saved) as read:
            result = server.lookup("2026-11-18")
        self.assertFalse(result["complete"])
        read.assert_called()
        self.assertEqual(saved["days"]["2026-11-18"]["events"][0]["title"], "Already saved")


if __name__ == "__main__":
    unittest.main()
