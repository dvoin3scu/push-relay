import unittest

from push_relay.sources import NOTIFY, SOURCES, Context, PayloadError
from tests.helpers import payload

CTX = Context(instance="radarr-4k", seerr_url="https://requests.example")


class ArrTest(unittest.TestCase):
    def test_radarr_grab(self):
        e = SOURCES["radarr"].parse(payload("radarr-grab"), CTX)
        self.assertEqual((e.kind, e.action, e.instance), ("media", "grab", "radarr-4k"))
        self.assertEqual(e.headline, "Drive (2011)")
        self.assertEqual(e.summary, "Movie grabbed!")
        self.assertEqual(e.details, ["WEBDL-2160p · FLUX · 9.0 GB", "NZBgeek (Prowlarr) · qBittorrent"])
        self.assertTrue(e.image.startswith("https://image.tmdb.org/"))
        self.assertEqual([l.label for l in e.links], ["TMDB", "Seerr"])
        self.assertEqual(e.links[1].url, "https://requests.example/movie/64690")

    def test_radarr_upgrade(self):
        e = SOURCES["radarr"].parse(payload("radarr-download"), CTX)
        self.assertEqual((e.action, e.label), ("upgrade", "Upgraded"))
        self.assertEqual(e.body, "Bluray-2160p · WtFnZb\nNZBgeek (Prowlarr) · SABnzbd")

    def test_instance_falls_back_to_payload(self):
        e = SOURCES["radarr"].parse(payload("radarr-grab"), Context(instance=""))
        self.assertEqual(e.instance, "Radarr 4K")

    def test_sonarr_import_complete(self):
        e = SOURCES["sonarr"].parse(payload("sonarr-import-complete"), CTX)
        self.assertEqual(e.headline, "Severance – S02E01–E03")
        self.assertEqual(e.summary, "3 episodes imported successfully!")
        self.assertEqual(e.details[0], "WEBDL-1080p · NTb")
        self.assertEqual(e.links[0].url, "https://www.themoviedb.org/tv/95396")

    def test_lidarr_grab(self):
        e = SOURCES["lidarr"].parse(payload("lidarr-grab"), CTX)
        self.assertEqual(e.headline, "Radiohead – OK Computer (1997)")
        self.assertEqual(e.image, "https://example.org/okc.jpg")

    def test_whisparr_has_no_tmdb_links(self):
        e = SOURCES["whisparr"].parse(payload("radarr-grab"), CTX)
        self.assertEqual((e.summary, e.links), ("Scene grabbed!", []))

    def test_health(self):
        e = SOURCES["radarr"].parse(payload("health-error"), CTX)
        self.assertEqual((e.kind, e.action, e.emoji, e.headline), ("health", "health_error", "🚨", "Download client"))
        e = SOURCES["sonarr"].parse(payload("health-restored"), CTX)
        self.assertEqual(e.body, "Resolved: Indexers unavailable due to failures: NZBgeek")
        e = SOURCES["prowlarr"].parse(payload("update"), CTX)
        self.assertEqual((e.action, e.body), ("update", "1.30.0 → 1.31.2"))

    def test_test_event_and_ignored_event(self):
        e = SOURCES["sonarr"].parse({"eventType": "Test"}, CTX)
        self.assertEqual((e.action, e.summary), ("test", "Test notification from radarr-4k"))
        self.assertIsNone(SOURCES["sonarr"].parse({"eventType": "SomethingNew"}, CTX))
        with self.assertRaises(PayloadError):
            SOURCES["sonarr"].parse({}, CTX)


class OtherSourcesTest(unittest.TestCase):
    def test_seerr(self):
        e = SOURCES["seerr"].parse(payload("seerr-pending"), Context(instance="", seerr_url="https://r"))
        self.assertEqual((e.action, e.label, e.headline, e.instance), ("request_pending", "Pending approval", "Dune: Part Two (2024)", "seerr"))
        self.assertEqual(e.details, ["Requested by alice"])
        self.assertEqual(e.links[1].url, "https://r/movie/693134")

    def test_decypharr(self):
        e = SOURCES["decypharr"].parse(payload("decypharr-repair-failed"), Context(instance=""))
        self.assertEqual((e.action, e.label, e.headline, e.emoji), ("repair_failed", "Repair failed", "Some.Show.S01E01", "❌"))
        self.assertEqual(e.details[-1], "shows · debrid")

    def test_notify_levels(self):
        ctx = Context(instance="speedtest")
        e = NOTIFY.parse({"urls": "bark://timeSensitive", "title": "**Speedtest**", "body": "Ping *12 ms*", "format": "markdown"}, ctx)
        self.assertEqual((e.severity, e.headline, e.body, e.instance), ("high", "Speedtest", "Ping 12 ms", "speedtest"))
        self.assertEqual(NOTIFY.parse({"urls": "barks://api.day.app/K?level=critical"}, ctx).severity, "urgent")
        self.assertEqual(NOTIFY.parse({"tag": "passive", "message": "x"}, ctx).severity, "low")
        self.assertEqual(NOTIFY.parse({"urls": "bark://critical?group=network"}, ctx).group, "network")
        self.assertEqual(NOTIFY.parse({"group": "subs", "message": "x"}, ctx).group, "subs")
        e = NOTIFY.parse({"body": "x", "type": "failure"}, ctx)
        self.assertEqual((e.severity, e.action, e.emoji), ("", "failure", ""))



class DispatcharrTest(unittest.TestCase):
    def parse(self, payload):
        return SOURCES["dispatcharr"].parse(payload, Context(instance="iptv"))

    def test_event_from_template(self):
        e = self.parse({"event": "vod_stop", "content_name": "Heat", "username": "alice", "client_ip": "10.0.0.5",
                        "channel_name": "", "message": ""})
        self.assertEqual((e.action, e.label, e.headline, e.kind), ("vod_stop", "VOD stopped", "Heat", "generic"))
        self.assertEqual(e.body, "alice · 10.0.0.5")

    def test_inferred_without_template(self):
        cases = {
            "channel_start": {"channel_name": "News 1", "stream_name": "News HD", "provider_name": "IPTV A"},
            "channel_stop": {"channel_name": "News 1", "runtime": "3725.4", "total_bytes": "1073741824"},
            "recording_start": {"channel_name": "News 1", "recording_id": "4"},
            "recording_interrupted": {"channel_name": "News 1", "recording_id": "4", "interrupted": "True"},
            "m3u_error": {"account_name": "IPTV A", "message": "HTTP 403"},
            "epg_refresh": {"source_name": "EPG A", "programs": "1200"},
            "login_failed": {"user": "admin", "client_ip": "1.2.3.4", "reason": "invalid credentials"},
            "blocked": {"profile": "all", "client_ip": "1.2.3.4", "reason": "network access denied"},
            "vod": {"content_name": "Heat", "content_uuid": "x"},
        }
        for action, fields in cases.items():
            self.assertEqual(self.parse(fields).action, action, fields)

    def test_details(self):
        e = self.parse({"channel_name": "News 1", "runtime": "3725.4", "total_bytes": "1073741824"})
        self.assertEqual((e.label, e.body), ("Channel stopped", "1h02m · 1.0 GB"))
        e = self.parse({"user": "admin", "client_ip": "1.2.3.4", "reason": "invalid credentials"})
        self.assertEqual((e.kind, e.headline, e.body), ("health", "admin", "invalid credentials\nadmin · 1.2.3.4"))


if __name__ == "__main__":
    unittest.main()


class DiscordTest(unittest.TestCase):
    CTX = Context(instance="packet-slapper", source="discord")

    def parse(self, payload):
        return SOURCES["discord"].parse(payload, self.CTX)

    def test_alert_embed(self):
        e = self.parse({"embeds": [{
            "title": "⚠ Packet Slapper speedtest", "color": 0xF39C12,
            "description": "⚠ Download **48 Mbps** is below 100 Mbps",
            "url": "https://www.speedtest.net/result/c/abc",
            "fields": [
                {"name": "⬇ Download", "value": "**48** Mbps", "inline": True},
                {"name": "⏱ Ping", "value": "**9** ms", "inline": True},
                {"name": "📍 Server", "value": "MEO · Lisbon, Portugal\nspeedtest.example", "inline": False},
            ],
            "footer": {"text": "2026-12-01 05:00 WET"},
        }]})
        self.assertEqual((e.action, e.label, e.emoji, e.headline), ("warning", "Alert", "⚠️", "Packet Slapper speedtest"))
        self.assertEqual(e.instance, "packet-slapper")
        self.assertEqual(e.details, [
            "⚠ Download 48 Mbps is below 100 Mbps",
            "⬇ Download 48 Mbps · ⏱ Ping 9 ms",
            "📍 Server: MEO · Lisbon, Portugal · speedtest.example",
            "2026-12-01 05:00 WET",
        ])
        self.assertEqual(e.url, "https://www.speedtest.net/result/c/abc")

    def test_status_from_emoji_and_colour(self):
        self.assertEqual(self.parse({"embeds": [{"title": "✅ Packet Slapper speedtest"}]}).action, "success")
        self.assertEqual(self.parse({"embeds": [{"title": "❌ Speedtest failed", "description": "timeout"}]}).action, "failure")
        self.assertEqual(self.parse({"embeds": [{"title": "VPN", "color": 0xE74C3C}]}).action, "failure")
        self.assertEqual(self.parse({"embeds": [{"title": "Packet Slapper speedtest", "color": 0x2ECC71}]}).action, "success")
        self.assertEqual(self.parse({"embeds": [{"title": "Servers", "color": 0x3498DB}]}).action, "info")

    def test_test_message(self):
        e = self.parse({"embeds": [{"title": "✅ Packet Slapper", "description": "Test message: your webhook works."}]})
        self.assertEqual((e.action, e.headline), ("test", "Packet Slapper"))
        e = self.parse({"content": "✅ Packet Slapper: test message."})
        self.assertEqual(e.action, "test")

    def test_plain_content(self):
        e = self.parse({"content": "⚠ Download 48 Mbps is below 100 Mbps\n**Packet Slapper speedtest**\n> Download: `48 Mbps`\n> Ping: `9 ms`"})
        self.assertEqual((e.action, e.headline), ("warning", "Packet Slapper speedtest"))
        self.assertEqual(e.details, ["⚠ Download 48 Mbps is below 100 Mbps", "Download: 48 Mbps", "Ping: 9 ms"])

    def test_http_link_dropped_and_empty_rejected(self):
        self.assertEqual(self.parse({"embeds": [{"title": "x", "url": "http://insecure"}]}).url, "")
        with self.assertRaises(PayloadError):
            self.parse({"username": "bot"})
