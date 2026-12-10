import asyncio
import datetime as dt
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
import unittest
from dnd_selftest import Dnd, SID
import dnd_bot_selftest
import dnd
import dnd_bot as bot

class ConfirmRequests(Dnd):
 def test_ttl_and_expiry(self):
  at=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
  rid=dnd.ask(SID,dict(self.data,ttl_minutes=30),at=at)['req_id']
  req=dnd.request(rid)
  self.assertEqual(req['ttl_minutes'],30)
  self.assertEqual(dnd.runs.stamp(req['content']['expires_at']),at+dt.timedelta(minutes=30))
  with patch.object(dnd,'defer_request') as deferred:
   dnd.expire_requests(at+dt.timedelta(minutes=31)); deferred.assert_not_called()
  self.assertEqual(dnd.read(dnd.root()/'decided'/(rid+'.json'))['decision'],'expire')
  for invalid in (0,241,True,1.5):
   with self.assertRaises(ValueError): dnd.ask(SID,dict(self.data,ttl_minutes=invalid))
 def test_failure_before_outbox(self): self.failure(False)
 def test_failure_during_log_before_publication(self): self.failure(True)
 def test_failure_writing_outbox(self):
  original=dnd.save
  def save(path,value):
   if path.parent.name=='outbox': raise OSError('synthetic outbox failure')
   return original(path,value)
  with patch.object(dnd,'save',side_effect=save), self.assertRaises(OSError):
   dnd.ask(SID,dict(self.data,ttl_minutes=30))
  rid=next((dnd.root()/'requests').glob('*.json')).stem
  self.assertEqual(dnd.read(dnd.root()/'decided'/(rid+'.json'))['decision'],'cancel')
  self.assertFalse((dnd.root()/'outbox'/(rid+'.json')).exists())
 def test_cancelled_request_rejects_bot_click(self):
  rid=self.asked(ttl_minutes=30)
  interaction=dnd_bot_selftest.BotTest.interaction(self,rid)
  self.assertTrue(dnd.decide(rid,'cancel',enqueue=False))
  req=dnd.request(rid)
  asyncio.run(bot.click(interaction,bot.custom_id(req,'a'),self.c))
  self.assertIn('已決定',interaction.response.rejected)
  self.assertEqual(dnd.read(dnd.root()/'decided'/(rid+'.json'))['decision'],'cancel')
 def test_bot_does_not_send_before_failed_ask_cancels(self):
  entered=threading.Event(); release=threading.Event(); errors=[]
  real_journal=dnd.journal
  def journal(kind, value):
   if kind=='log' and value.get('kind')=='yellow':
    entered.set(); release.wait(5); raise OSError('synthetic failure')
   return real_journal(kind,value)
  def ask():
   try: dnd.ask(SID,dict(self.data,ttl_minutes=30))
   except OSError: errors.append('OSError')
  channel=SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=11,channel=SimpleNamespace(id=789))),fetch_message=AsyncMock())
  client=SimpleNamespace(settings=self.c,destination=AsyncMock(return_value=channel),wait_until_ready=AsyncMock())
  with patch.object(dnd,'journal',side_effect=journal):
   thread=threading.Thread(target=ask); thread.start()
   try:
    self.assertTrue(entered.wait(5))
    asyncio.run(bot.Bot.worker.coro(client))
   finally:
    release.set(); thread.join(5)
  self.assertEqual(errors,['OSError'])
  channel.send.assert_not_awaited()
 def failure(self, after):
  ctx=patch.object(dnd,'journal',side_effect=OSError('fixture')) if after else patch.object(dnd,'register_issued',side_effect=OSError('fixture'))
  with ctx, self.assertRaises(OSError): dnd.ask(SID,dict(self.data,ttl_minutes=30))
  paths=list((dnd.root()/'requests').glob('*.json')); self.assertEqual(len(paths),1)
  rid=paths[0].stem
  self.assertEqual(dnd.read(dnd.root()/'decided'/(rid+'.json'))['decision'],'cancel')
  self.assertFalse((dnd.root()/'outbox'/(rid+'.json')).exists())
  channel=SimpleNamespace(send=AsyncMock(),fetch_message=AsyncMock())
  client=SimpleNamespace(settings=self.c,destination=AsyncMock(return_value=channel),wait_until_ready=AsyncMock())
  asyncio.run(bot.Bot.worker.coro(client)); channel.send.assert_not_awaited()

if __name__=='__main__': unittest.main()
