"""Replay the two orders of the mural correction incident over HTTP."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.support import ServiceCase, TakeGate
from wire import json_text, request_json


class MuralIncident(ServiceCase):
    def test_committed_left_then_correction(self):
        first = self.first_edition()
        self.open_sample('A')
        self.open_sample('B')
        self.drop_ids.add('a-left')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.delivery, '/takes', {
                'sample_id': 'A', 'side': 'left', 'request_id': 'a-left',
            })
        left = self.original('a-left')
        self.assertEqual(left['panel']['rows'], ['LS'])
        self.assertEqual(left['panel']['sources'], {'left': 'river:E0', 'seam': 'river:E0'})
        corrected = self.release(self.correction(first), 'correction')
        self.assertEqual(corrected['rows'], ['LTU'])
        self.restart()
        self.assertEqual(self.take('A', 'left', 'a-left'), left)
        right = self.take('A', 'right', 'a-right')
        empty = self.take('B', 'right', 'b-right')
        status, closing = request_json(self.delivery, '/closings', {'sample_id': 'A'})
        observed = {
            'case': 'left_delivered_before_correction',
            'edition': corrected['edition_id'],
            'original_left': left,
            'original_order_right': right,
            'empty_order_right': empty,
            'closing_status': status,
            'closing': closing,
        }
        print('POINTWISE_INCIDENT ' + json_text(observed), flush=True)
        self.assertEqual(status, 200, closing)
        self.assertEqual(right['panel']['rows'], ['SU'])
        self.assertEqual(right['panel']['sources'], {'seam': 'river:E0', 'right': 'river:E1'})
        self.assertEqual(empty['panel']['rows'], ['TU'])
        self.assertEqual(empty['panel']['sources'], {'seam': 'river:E1', 'right': 'river:E1'})
        self.assertEqual(closing['rows'], ['LSU'])
        self.assertEqual(closing['sources'], {'left': 'river:E0', 'seam': 'river:E0', 'right': 'river:E1'})
        self.assertEqual(closing['takes'], {'left': left, 'right': right})
        self.assertEqual(self.archive(), closing)

    def test_correction_before_held_first_delivery(self):
        first = self.first_edition()
        self.open_sample('B')
        proof = self.correction(first)
        gate = self.gate = TakeGate('b-held')
        with ThreadPoolExecutor(max_workers=1) as worker:
            held = worker.submit(self.take, 'B', 'right', 'b-held')
            try:
                self.assertTrue(gate.reached.wait(5), 'take did not reach the pre-commit gate')
                self.assertEqual(self.original('b-held', 202)['status'], 'pending')
                self.assertEqual(self.open_sample('B')['available'], ['left', 'right'])
                corrected = self.release(proof, 'correction')
                self.assertEqual(self.get(self.edition, '/editions/river')['rows'], ['LTU'])
            finally:
                gate.resume.set()
            right = held.result(timeout=10)
        observed = {
            'case': 'correction_before_first_delivery',
            'edition': corrected['edition_id'],
            'first_right': right,
        }
        print('POINTWISE_INCIDENT ' + json_text(observed), flush=True)
        self.assertEqual(right['panel']['rows'], ['TU'], 'STALE_FIRST_TAKE')
        self.assertEqual(right['panel']['sources'], {'seam': 'river:E1', 'right': 'river:E1'})
        self.assertEqual(self.original('b-held'), right)
        left = self.take('B', 'left', 'b-left')
        closing = self.close_sample('B')
        self.assertEqual(closing['rows'], ['LTU'])
        self.assertEqual(closing['takes'], {'left': left, 'right': right})


if __name__ == '__main__':
    unittest.main(verbosity=2)
