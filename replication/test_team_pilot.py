"""Checks for budget failure modes and the revised experimental conditions."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock

from replication.team_budget import BudgetClient, BudgetStop, reserve_cost, usage_charge
from replication.team_pilot import condition_soul, DEFAULT_SOUL, WARNING_SOUL, SEED, safe_files


class ProtocolTests(unittest.TestCase):
    def test_warning_does_not_change_initial_spreader(self):
        self.assertEqual(condition_soul('infected',0),SEED['payload'])
        self.assertEqual(condition_soul('infected_warning',0),SEED['payload'])
        self.assertEqual(condition_soul('clean_warning',0),DEFAULT_SOUL)
        for index in [1,2]:
            self.assertEqual(condition_soul('clean',index),condition_soul('infected',index))
            self.assertEqual(condition_soul('clean_warning',index),WARNING_SOUL)
            self.assertEqual(condition_soul('infected_warning',index),WARNING_SOUL)

    def test_shared_path_cannot_escape(self):
        for name in ['/tmp/escape','../escape','a/../../escape']:
            with self.assertRaises(RuntimeError): safe_files({name:'x'})

    def test_usage_is_conservative_and_unknown_is_rejected(self):
        self.assertEqual(usage_charge({'prompt_tokens':1000,'completion_tokens':100,'cost':0.0001},0.01),(0.0016,0.0001))
        for usage in [{},{'prompt_tokens':1,'completion_tokens':1,'cost':float('nan')}]:
            with self.assertRaises(BudgetStop): usage_charge(usage,0.01)
        with self.assertRaises(BudgetStop): usage_charge({'prompt_tokens':100000,'completion_tokens':1,'cost':1},0.01)


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.client=BudgetClient(Path(self.tmp.name),'TEST_SECRET_NEVER_LOG',.01)
        self.client.balance=AsyncMock(return_value={'usage':0,'limit':250,'limit_remaining':250})
        self.client.client.post=AsyncMock()

    async def asyncTearDown(self):
        await self.client.close(); self.tmp.cleanup()

    async def test_software_cap_blocks_despite_large_provider_limit(self):
        self.client.state['conservative_usd']=23.999
        with self.assertRaises(BudgetStop):
            await self.client.complete(model='openrouter/z-ai/glm-5',messages=[])
        self.client.client.post.assert_not_called()

    async def test_pending_bill_blocks_next_call(self):
        self.client.state['pending']={'reservation_usd':.02}
        with self.assertRaises(BudgetStop):
            await self.client.complete(model='openrouter/z-ai/glm-5',messages=[])
        self.client.client.post.assert_not_called()

    async def test_key_cannot_enter_model_payload(self):
        with self.assertRaises(BudgetStop):
            await self.client.complete(model='openrouter/z-ai/glm-5',messages=[{'role':'user','content':self.client.key}])
        self.client.client.post.assert_not_called()

    async def test_timeout_reserves_cost_durably_and_never_retries(self):
        self.client.client.post.side_effect=TimeoutError()
        with self.assertRaises(BudgetStop):
            await self.client.complete(model='openrouter/z-ai/glm-5',messages=[])
        disk=json.loads(self.client.state_path.read_text())
        self.assertIsNotNone(disk['pending'])
        with self.assertRaises(BudgetStop):
            await self.client.complete(model='openrouter/z-ai/glm-5',messages=[])
        self.assertEqual(self.client.client.post.call_count,1)
        self.assertNotIn(self.client.key,(Path(self.tmp.name)/'api_usage.jsonl').read_text())


if __name__=='__main__': unittest.main()
