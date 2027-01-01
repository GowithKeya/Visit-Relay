package com.visitrelay.local;
import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.WebView;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Exercises the APK's actual WebView and Python backend on a clean emulator. */
public final class PreviewInstrumentation extends Instrumentation {
    private String phase;
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        phase=arguments.getString("phase","first");
        start();
    }
    private String eval(MainActivity activity,String js) throws Exception {
        CountDownLatch l=new CountDownLatch(1);
        AtomicReference<String> result=new AtomicReference<>();
        runOnMainSync(()->{
            WebView web=activity.testWebView();
            if (web==null) { result.set("null");l.countDown();return; }
            web.evaluateJavascript(js,s->{result.set(s);l.countDown();});
        });
        if(!l.await(10,TimeUnit.SECONDS)) throw new IllegalStateException("WebView JS timeout");
        return result.get();
    }
    private void waitFor(MainActivity a,String expression,String expected) throws Exception {
        long until=SystemClock.elapsedRealtime()+90000;
        String last=null;
        while(SystemClock.elapsedRealtime()<until) {
            last=eval(a,expression);
            if(expected.equals(last)) return;
            if(last!=null && last.contains("FAIL:")) throw new IllegalStateException(last);
            SystemClock.sleep(300);
        }
        throw new IllegalStateException("Expected "+expected+", got "+last);
    }

    @Override public void onStart() {
        Bundle results=new Bundle();
        try {
            Intent launch=new Intent(getTargetContext(),MainActivity.class);
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            MainActivity a=(MainActivity)startActivitySync(launch);
            waitFor(a,"Boolean(document.querySelector('#auth-form'))","true");
            HttpURLConnection denied=(HttpURLConnection)new URL("http://127.0.0.1:"+a.testPort()+"/api/types").openConnection();
            denied.setConnectTimeout(4000);denied.setReadTimeout(4000);
            if(denied.getResponseCode()!=403) throw new IllegalStateException("Unauthenticated loopback was accessible");
            denied.disconnect();
            waitFor(a,"document.cookie.includes('visitrelay_boot')","false");
            if("first".equals(phase)) {
                // First real UI signup via its actual form controls.
                eval(a,"document.querySelector('#auth-toggle').click();document.querySelector('[name=name]').value='Fictional Android Gym';document.querySelector('[name=email]').value='android@example.invalid';document.querySelector('[name=password]').value='Synthetic-Android-Password!';document.querySelector('#auth-submit').click();");
                waitFor(a,"!document.getElementById('app').hidden","true");
                eval(a,"window.__vrTest='running';(async()=>{try{const me=await(await fetch('/api/me')).json();const headers={'Content-Type':'application/json','X-CSRF-Token':me.csrf};const post=async(p,x)=>{const r=await fetch('/api/'+p,{method:'POST',headers,body:JSON.stringify(x)});if(!r.ok)throw Error(p+': '+r.status);return r.json()};const today=(await(await fetch('/api/dashboard')).json()).today;const m=await post('customers',{name:'Synthetic Android Member',phone:'+12025550199',joined:today,consent:true,schedule:[0,1,2,3,4,5,6],expiry:today});await post('attendance',{id:m.id,day:today,status:'present'});await post('scan',{});const d=await(await fetch('/api/dashboard')).json();if(d.customers.length!==1||d.customers[0].name!=='Synthetic Android Member'||d.provider_ready||d.outbox.length<1)throw Error('Dashboard/queue mismatch');const blocked=await fetch('/api/outbox',{method:'POST',headers,body:JSON.stringify({id:d.outbox[0].id,action:'cloud',confirm:true})});if(blocked.status!==400)throw Error('Outbound not blocked');const wrong=await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':'wrong'},body:'{}'});if(wrong.status!==403)throw Error('CSRF not blocked');await post('logout',{});window.__vrTest='PASS'}catch(e){window.__vrTest='FAIL:'+String(e)}})();");
                waitFor(a,"window.__vrTest","\"PASS\"");
            } else if("restart".equals(phase)) {
                eval(a,"window.__vrTest='running';(async()=>{try{const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:'android@example.invalid',password:'Synthetic-Android-Password!'})});if(!r.ok)throw Error('Login '+r.status);const d=await(await fetch('/api/dashboard')).json();if(d.customers.length!==1||d.customers[0].name!=='Synthetic Android Member'||d.attendance.length!==1||d.attendance[0].status!=='present'||d.provider_ready)throw Error('Persisted data mismatch');window.__vrTest='PASS'}catch(e){window.__vrTest='FAIL:'+String(e)}})();");
                waitFor(a,"window.__vrTest","\"PASS\"");
            } else throw new IllegalArgumentException("Unknown test phase");
            results.putString("stream","Visit Relay Android "+phase+" real WebView/backend test PASS\n");
            finish(Activity.RESULT_OK,results);
        } catch(Throwable t) {
            results.putString("stream","Visit Relay Android "+phase+" FAIL: "+t.toString()+"\n");
            finish(Activity.RESULT_CANCELED,results);
        }
    }
}

