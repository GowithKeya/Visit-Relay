// Exercise the exact browser-facing API helper with controlled fetch results.
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
import assert from 'node:assert/strict';
const script=readFileSync(new URL('./web/app.js',import.meta.url),'utf8');
const helper=script.slice(script.indexOf('const API_TIMEOUT_MS='),script.indexOf('const wrap='));
assert.match(helper,/^const API_TIMEOUT_MS=/);

function load(fetch){
    let cleared=0;
    const box=vm.createContext({
        fetch, AbortController,
        setTimeout(fn,ms) { return setTimeout(fn,Math.min(ms,10)); },
        clearTimeout(timer) { cleared++; clearTimeout(timer); },
    });
    vm.runInContext("let csrf='original-csrf';"+helper,box);
    return { api:box.api, csrf:()=>vm.runInContext('csrf',box), cleared:()=>cleared };
}
test('stalled mutation is cancelled once and never blindly retried',async()=>{
    let calls=0, aborts=0;
    const {api,cleared}=load((url,opt)=>{
        calls++;
        assert.equal(url,'/api/visit');
        assert.equal(opt.headers['X-CSRF-Token'],'original-csrf');
        assert.equal(opt.method,'POST');
        return new Promise((resolve,reject)=>opt.signal.addEventListener('abort',()=>{
            aborts++; reject(new Error('abort'));
        },{once:true}));
    });
    await assert.rejects(api('visit',{id:1,points:10}),/Refresh and check the result before trying again/);
    assert.equal(calls,1);
    assert.equal(aborts,1);
    assert.equal(cleared(),1);
});
test('response decoding failures are useful and do not retry',async()=>{
    const {api}=load(async()=>new Response('<html>gateway failed</html>',{status:503}));
    await assert.rejects(api('dashboard'),/Unexpected server response/);
    await assert.rejects(api('appointments',{}),/Refresh and check the result/);
});
test('success preserves API shape and rotates csrf; server errors retain message',async()=>{
    let calls=0;
    const {api,csrf,cleared}=load(async(url,opt)=>{
        if(calls++===0) return new Response(JSON.stringify({csrf:'new-token',ok:true}));
        assert.equal(opt.headers['X-CSRF-Token'],'new-token');
        return new Response(JSON.stringify({error:'Workspace busy.'}),{status:503});
    });
    const result=await api('login',{});
    assert.equal(result.ok,true);
    assert.equal(csrf(),'new-token');
    await assert.rejects(api('scan',{}),/Workspace busy.*Refresh and check the result/);
    assert.equal(calls,2);
    assert.equal(cleared(),2);
});
