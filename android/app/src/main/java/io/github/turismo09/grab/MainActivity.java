package io.github.turismo09.grab;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final int PICK = 1;
    private static final Pattern LINK = Pattern.compile("https?://\\S+");
    private static WeakReference<MainActivity> current = new WeakReference<>(null);
    private static boolean asked;

    private WebView web;
    private String base;
    private String shared;
    private boolean ready;
    private ValueCallback<Uri[]> picking;
    private ClipboardManager clipboard;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        current = new WeakReference<>(this);
        clipboard = getSystemService(ClipboardManager.class);

        FrameLayout root = new FrameLayout(this);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.back));
        root.addView(web);
        setContentView(root);
        // keeps the page out from under the camera, the bars and the keyboard
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets in = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(in.left, in.top, in.right, in.bottom);
                return WindowInsets.CONSUMED;
            }
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);  // for the files you pick
        web.addJavascriptInterface(new Bridge(), "Phone");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return base == null || !request.getUrl().toString().startsWith(base);  // only Grab's own page
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (picking != null) picking.onReceiveValue(null);
                picking = callback;
                Intent intent = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE)
                        .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try {
                    startActivityForResult(intent, PICK);
                } catch (ActivityNotFoundException e) {
                    picking = null;
                    return false;
                }
                return true;
            }
        });

        takeLink(getIntent());
        boolean test = getIntent().getBooleanExtra("test", false);
        new Thread(() -> startPython(test), "start").start();
    }

    private void startPython(boolean test) {
        try {
            synchronized (MainActivity.class) {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
            }
            PyObject droid = Python.getInstance().getModule("droid");
            String address = droid.callAttr("start", getFilesDir().getPath() + "/grab",
                    getApplicationInfo().nativeLibraryDir, null, new Host(this)).toString();
            runOnUiThread(() -> {
                base = address;
                web.loadUrl(address);
            });
            if (test) Python.getInstance().getModule("check").callAttr("run_phone");
        } catch (Throwable e) {
            Log.e("Grab", "couldn't start", e);
            runOnUiThread(() -> {
                TextView text = new TextView(this);
                text.setPadding(60, 120, 60, 60);
                text.setTextIsSelectable(true);
                text.setText("Grab couldn't start:\n\n" + e);
                setContentView(text);
            });
        }
    }

    static void askToNotify() {
        MainActivity now = current.get();
        if (now == null || asked || Build.VERSION.SDK_INT < 33) return;
        asked = true;
        if (now.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            now.runOnUiThread(() -> now.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 2));
    }

    // links shared from other apps

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        takeLink(intent);
        openShared();
    }

    private void takeLink(Intent intent) {
        String text = Intent.ACTION_SEND.equals(intent.getAction()) ? intent.getStringExtra(Intent.EXTRA_TEXT) : null;
        Matcher link = LINK.matcher(text == null ? "" : text);
        if (link.find()) shared = link.group();
    }

    private void openShared() {
        if (!ready || shared == null) return;
        web.evaluateJavascript("openLink(" + JSONObject.quote(shared) + ")", null);
        shared = null;
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK || picking == null) return;
        ArrayList<Uri> files = new ArrayList<>();
        if (result == RESULT_OK && data != null) {
            ClipData many = data.getClipData();
            if (many != null) for (int i = 0; i < many.getItemCount(); i++) files.add(many.getItemAt(i).getUri());
            else if (data.getData() != null) files.add(data.getData());
        }
        picking.onReceiveValue(files.isEmpty() ? null : files.toArray(new Uri[0]));
        picking = null;
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.goBack ? goBack() : false", done -> {
            if (!"true".equals(done)) moveTaskToBack(true);
        });
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    // the page calls this
    private class Bridge {
        @JavascriptInterface
        public String call(String what, String arg) {
            switch (what) {
                case "ready":
                    runOnUiThread(() -> {
                        ready = true;
                        openShared();
                    });
                    break;
                case "paste":
                    ClipData clip = clipboard.getPrimaryClip();
                    if (clip == null || clip.getItemCount() == 0) return "";
                    CharSequence text = clip.getItemAt(0).coerceToText(MainActivity.this);
                    Matcher link = LINK.matcher(text == null ? "" : text);
                    return link.find() ? link.group() : text == null ? "" : text.toString();
                case "open":
                    show(new Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse(arg), typeOf(arg)));
                    break;
                case "share":
                    share(arg);
                    break;
            }
            return "";
        }

        private String typeOf(String address) {
            String type = getContentResolver().getType(Uri.parse(address));
            return type == null ? "*/*" : type;
        }

        private void share(String list) {
            ArrayList<Uri> files = new ArrayList<>();
            try {
                JSONArray all = new JSONArray(list);
                for (int i = 0; i < all.length(); i++) files.add(Uri.parse(all.getString(i)));
            } catch (JSONException e) {
                return;
            }
            if (files.isEmpty()) return;
            Intent send = files.size() == 1
                    ? new Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, files.get(0)).setType(typeOf(files.get(0).toString()))
                    : new Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, files).setType("*/*");
            ClipData clip = ClipData.newRawUri("", files.get(0));
            for (int i = 1; i < files.size(); i++) clip.addItem(new ClipData.Item(files.get(i)));
            send.setClipData(clip);
            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            show(Intent.createChooser(send, null));
        }

        private void show(Intent intent) {
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            runOnUiThread(() -> {
                try {
                    startActivity(intent);
                } catch (RuntimeException e) {
                    Toast.makeText(MainActivity.this, "Can't open that here. It's in Downloads, in the Grab folder", Toast.LENGTH_LONG).show();
                }
            });
        }
    }
}
