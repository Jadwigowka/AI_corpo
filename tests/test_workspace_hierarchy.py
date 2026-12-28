import unittest

from agent_manager_v2.workspace import AgentManagerWorkspace


class PositionOrderingTests(unittest.TestCase):
    def test_positions_are_sorted_from_senior_to_junior(self):
        roles = [
            "Worker",
            "Assistant",
            "Mid Level Executive",
            "Chief Executive Officer (AI role)",
            "High Level Executive",
            "Chair of the Board of Directors",
            "Low Level Executive",
        ]
        ordered = sorted(roles, key=AgentManagerWorkspace._position_sort_key)
        self.assertEqual(
            ordered,
            [
                "Chief Executive Officer (AI role)",
                "Chair of the Board of Directors",
                "High Level Executive",
                "Mid Level Executive",
                "Assistant",
                "Low Level Executive",
                "Worker",
            ],
        )


if __name__ == "__main__":
    unittest.main()
