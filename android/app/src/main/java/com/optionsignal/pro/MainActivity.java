package com.optionsignal.pro;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
import java.net.*;
public class MainActivity extends Activity {
 static boolean started=false; WebView web; TextView status; int zoom=100;
 @Override public void onCreate(Bundle b){super.onCreate(b);
 LinearLayout root=new LinearLayout(this);root.setOrientation(1);
 status=new TextView(this);status.setText("Starting local strategy engine...");root.addView(status);
 LinearLayout row=new LinearLayout(this);root.addView(row);
 web=new WebView(this);web.getSettings().setJavaScriptEnabled(true);web.getSettings().setDomStorageEnabled(true);web.getSettings().setAllowFileAccess(false);web.getSettings().setSupportZoom(true);web.getSettings().setBuiltInZoomControls(true);web.getSettings().setDisplayZoomControls(false);web.getSettings().setUseWideViewPort(true);
 web.setWebViewClient(new WebViewClient(){public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest q){return !"127.0.0.1".equals(q.getUrl().getHost());}});
 button(row,"Home",()->web.loadUrl("http://127.0.0.1:18765/"));button(row,"−",()->{zoom=Math.max(50,zoom-10);web.getSettings().setTextZoom(zoom);});button(row,"+",()->{zoom=Math.min(200,zoom+10);web.getSettings().setTextZoom(zoom);});
 root.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
 synchronized(MainActivity.class){if(!started){started=true;new Thread(()->{try{File zip=new File(getFilesDir(),"dashboard.zip");try(InputStream in=getAssets().open("dashboard.zip");OutputStream out=new FileOutputStream(zip)){byte[] buf=new byte[16384];int n;while((n=in.read(buf))!=-1)out.write(buf,0,n);}if(!Python.isStarted())Python.start(new AndroidPlatform(this));Python.getInstance().getModule("mobile_entry").callAttr("serve",getFilesDir().getAbsolutePath(),zip.getAbsolutePath());}catch(Throwable e){started=false;runOnUiThread(()->status.setText("Engine error: "+e));}}).start();}}
 new Thread(()->{for(int i=0;i<120;i++){try{HttpURLConnection c=(HttpURLConnection)new URL("http://127.0.0.1:18765/").openConnection();c.setConnectTimeout(1000);c.setReadTimeout(1000);int code=c.getResponseCode();c.disconnect();if(code==200){runOnUiThread(()->{status.setText("Local engine • Yahoo data delayed");web.loadUrl("http://127.0.0.1:18765/");});return;}}catch(Exception e){}try{Thread.sleep(1000);}catch(Exception e){return;}}runOnUiThread(()->{if(started)status.setText("Startup timed out. Reopen app.");});}).start();
 }
 void button(LinearLayout row,String label,Runnable a){Button b=new Button(this);b.setText(label);b.setOnClickListener(v->a.run());row.addView(b,new LinearLayout.LayoutParams(0,-2,1));}
}
