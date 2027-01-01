import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit,parse_qs
import render_demo_start as boot

class RenderConfig(unittest.TestCase):
    def sample(self):
        return {'RENDER':'true','RENDER_EXTERNAL_URL':'https://visit-demo.onrender.com','VISITRELAY_MODE':'demo',
                'VISITRELAY_SIGNUP_ENABLED':'0','WHATSAPP_ENABLE':'0','IS_PULL_REQUEST':'false',
                'VISITRELAY_RATE_SECRET':'a'*40,'CRON_SECRET':'b'*40,
                'DATABASE_URL':'postgresql://demo:synthetic-password@private-db/visitrelay_demo','PORT':'10000'}
    def test_exact_origin_tls_and_gunicorn(self):
        env=boot.render_environment(self.sample())
        self.assertEqual(env['VISITRELAY_ORIGIN'],'https://visit-demo.onrender.com')
        self.assertEqual(parse_qs(urlsplit(env['DATABASE_URL']).query)['sslmode'],['require'])
        self.assertEqual(env['GUNICORN_CMD_ARGS'],'')
        self.assertEqual(boot.gunicorn_argv(env)[1:5],['-m','gunicorn','--bind','0.0.0.0:10000'])
        self.assertEqual(boot.gunicorn_argv(env)[-1],'app:app')
        strict=self.sample();strict['DATABASE_URL']+='?sslmode=verify-full'
        self.assertEqual(parse_qs(urlsplit(boot.render_environment(strict)['DATABASE_URL']).query)['sslmode'],['verify-full'])
    def test_fail_closed_config(self):
        bad=[('VISITRELAY_MODE','production'),('VISITRELAY_SIGNUP_ENABLED','1'),('WHATSAPP_ENABLE','1'),
            ('VISITRELAY_TEST','1'),('VERCEL','1'),('IS_PULL_REQUEST','true'),('RENDER_EXTERNAL_URL','http://demo.onrender.com'),
            ('RENDER_EXTERNAL_URL','https://attacker.invalid'),('VISITRELAY_ORIGIN','https://different.onrender.com'),
            ('DATABASE_URL','postgresql://demo:fake@private-db/visitrelay_production'),('PORT','65536'),('CRON_SECRET','short')]
        for key,v in bad:
            with self.subTest(key=key):
                e=self.sample();e[key]=v
                with self.assertRaises(RuntimeError):boot.render_environment(e)
        e=self.sample();e['DATABASE_URL']+='?sslmode=disable'
        with self.assertRaises(RuntimeError):boot.render_environment(e)
        e=self.sample();e['CRON_SECRET']=e['VISITRELAY_RATE_SECRET']
        with self.assertRaises(RuntimeError):boot.render_environment(e)
    def test_seed_only_when_empty(self):
        store=Mock();seed=Mock(return_value=0)
        with patch.object(boot,'preflight') as pre,patch.object(boot,'valid_seed',side_effect=[False,True]):
            boot.prepare_demo(store,seed)
            pre.assert_called_once_with(store);store.migrate.assert_called_once();seed.assert_called_once()
        seed.reset_mock();store.reset_mock()
        with patch.object(boot,'preflight'),patch.object(boot,'valid_seed',return_value=True):
            boot.prepare_demo(store,seed);seed.assert_not_called()
        with patch.object(boot,'preflight',side_effect=RuntimeError('unexpected database')):
            with self.assertRaises(RuntimeError):boot.prepare_demo(store,seed)
            seed.assert_not_called()
        with patch.object(boot,'preflight'),patch.object(boot,'valid_seed',side_effect=[False,False]):
            with self.assertRaises(RuntimeError):boot.prepare_demo(store,seed)

if __name__=='__main__':unittest.main(verbosity=2)
