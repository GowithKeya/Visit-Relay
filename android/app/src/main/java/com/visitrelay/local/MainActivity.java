package com.visitrelay.local;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.InputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.List;

public final class MainActivity extends Activity {
    private static final int PICK_LOGO = 130;
    private static final String[] WEB_FILES = {"index.html","app.js","styles.css","Visit-Relay-Logo.png"};
    private FrameLayout container;
    private WebView web;
    private volatile int localPort;
    private ValueCallback<Uri[]> fileCallback;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        setTitle("Visit Relay");
        container = new FrameLayout(this);
        setContentView(container);
        container.setOnApplyWindowInsetsListener((view,insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
                view.setPadding(bars.left,bars.top,bars.right,bars.bottom);
            } else {
                view.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            }
            return insets;
        });
        TextView loading = new TextView(this);
        loading.setText("Visit Relay\nStarting your private local workspace…");
        loading.setTextSize(18);
        loading.setPadding(32,32,32,32);
        container.addView(loading);
        new Thread(() -> {
            try {
                File uiDir = prepareAssets();
                synchronized (MainActivity.class) {
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                }
                List<PyObject> address = Python.getInstance().getModule("android_bridge")
                        .callAttr("start", getFilesDir().getAbsolutePath(), uiDir.getAbsolutePath()).asList();
                final int port = address.get(0).toInt();
                final String token = address.get(1).toJava(String.class);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    localPort = port;
                    openWorkspace(token);
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    loading.setText("Visit Relay could not start. Close the app, then try again. Your saved records have not been reset.");
                });
            }
        },"visitrelay-start").start();
    }

    private File prepareAssets() throws Exception {
        File root = new File(getFilesDir(),"ui");
        File folder = new File(root,"web");
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IllegalStateException("Could not create UI directory");
        for (String name:WEB_FILES) {
            File target = new File(folder,name);
            android.util.AtomicFile out = new android.util.AtomicFile(target);
            FileOutputStream stream = null;
            try (InputStream in = getAssets().open("web/"+name)) {
                stream = out.startWrite();
                byte[] buffer = new byte[8192]; int n;
                while ((n=in.read(buffer))!=-1) stream.write(buffer,0,n);
                out.finishWrite(stream); stream=null;
            } finally {
                if (stream!=null) out.failWrite(stream);
            }
        }
        return root;
    }

    private boolean allowed(Uri uri) {
        return uri!=null && "http".equals(uri.getScheme()) && "127.0.0.1".equals(uri.getHost())
                && localPort!=0 && uri.getPort()==localPort && uri.getUserInfo()==null;
    }

    private WebResourceResponse blocked() {
        return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",Collections.emptyMap(),
                new ByteArrayInputStream("External requests are blocked.".getBytes(StandardCharsets.UTF_8)));
    }

    private void openWorkspace(String bootToken) {
        web = new WebView(this);
        WebView.setWebContentsDebuggingEnabled(false);
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true); // existing audited local dashboard
        settings.setDomStorageEnabled(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSaveFormData(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        if (Build.VERSION.SDK_INT>=26) settings.setSafeBrowsingEnabled(true);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request) {
                return !allowed(request.getUrl());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request) {
                if (!allowed(request.getUrl())) return blocked();
                return null;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params) {
                if(fileCallback!=null) fileCallback.onReceiveValue(null);
                fileCallback=callback;
                Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("image/*");
                try { startActivityForResult(intent,PICK_LOGO); }
                catch (Exception e) { callback.onReceiveValue(null); fileCallback=null; }
                return true;
            }
        });
        container.removeAllViews();
        container.addView(web,new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.MATCH_PARENT));
        String address="http://127.0.0.1:"+localPort+"/";
        CookieManager cookies=CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(web,false);
        // Secret only goes to app-private cookie storage: HttpOnly, never JS or URLs.
        // Every localhost endpoint rejects calls without this per-process credential.
        cookies.setCookie(address,"visitrelay_boot="+bootToken+"; HttpOnly; SameSite=Strict; Path=/", ok -> {
            if (web!=null && !isDestroyed() && Boolean.TRUE.equals(ok)) web.loadUrl(address);
        });
    }

    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==PICK_LOGO && fileCallback!=null) {
            Uri selected=result==RESULT_OK && data!=null ? data.getData():null;
            fileCallback.onReceiveValue(selected==null?null:new Uri[]{selected});
            fileCallback=null;
        }
    }

    @Override protected void onPause() { super.onPause(); if(web!=null) web.onPause(); CookieManager.getInstance().flush(); }
    @Override protected void onResume() { super.onResume(); if(web!=null) web.onResume(); }
    @Override public void onBackPressed() { if(web!=null && web.canGoBack()) web.goBack(); else super.onBackPressed(); }
    @Override protected void onDestroy() {
        if(fileCallback!=null) { fileCallback.onReceiveValue(null);fileCallback=null; }
        if(web!=null) { container.removeView(web);web.destroy();web=null; }
        super.onDestroy();
    }

    public WebView testWebView() { return web; }
    public int testPort() { return localPort; }
}

