#!/usr/bin/env python3
import unittest

from run import origin_agent_and_local, summarize_tunnel_v1


class OriginLocal(unittest.TestCase):
    def test_reads_config_fields(self):
        name, local = origin_agent_and_local(
            {
                "type": "agent",
                "details": {
                    "name": "MGT-Server",
                    "config_data": {
                        "fields": [
                            {"name": "local_ip", "value": "127.0.0.1"},
                            {"name": "local_port", "value": "25565"},
                        ]
                    },
                },
            }
        )
        self.assertEqual(name, "MGT-Server")
        self.assertEqual(local, "127.0.0.1:25565")

    def test_ignores_non_agent(self):
        self.assertEqual(origin_agent_and_local({"type": "not-set"}), (None, None))


class SummarizeV1(unittest.TestCase):
    def test_includes_local(self):
        summary = summarize_tunnel_v1(
            {
                "id": "t1",
                "name": "Minecraft Java",
                "user_enabled": True,
                "offline_reasons": None,
                "tunnel_type": "minecraft-java",
                "port_type": "tcp",
                "origin": {
                    "type": "agent",
                    "details": {
                        "name": "MGT-Server",
                        "config_data": {
                            "fields": [
                                {"name": "local_ip", "value": "127.0.0.1"},
                                {"name": "local_port", "value": "25566"},
                            ]
                        },
                    },
                },
                "connect_addresses": [],
                "public_allocations": [],
            }
        )
        self.assertEqual(summary["local"], "127.0.0.1:25566")
        self.assertEqual(summary["agent_name"], "MGT-Server")


if __name__ == "__main__":
    unittest.main()
