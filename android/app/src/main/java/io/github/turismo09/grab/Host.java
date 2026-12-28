package io.github.turismo09.grab;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Locale;

// the python side calls these
public class Host {
    private final Context context;

    Host(Context context) {
        this.context = context.getApplicationContext();
    }

    static String typeOf(String name) {
        String ext = name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
        String type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        return type == null ? "application/octet-stream" : type;
    }

    public String where() {
        return "Downloads, in the Grab folder";
    }

    public void busy(int count) {
        Work.set(context, count);
        if (count > 0) MainActivity.askToNotify();
    }

    // copies a finished file to Downloads, gives back its address or null
    public String keep(String path, String folder) {
        File file = new File(path);
        ContentResolver files = context.getContentResolver();
        ContentValues about = new ContentValues();
        about.put(MediaStore.MediaColumns.DISPLAY_NAME, file.getName());
        about.put(MediaStore.MediaColumns.MIME_TYPE, typeOf(file.getName()));
        about.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Grab" + (folder.isEmpty() ? "" : "/" + folder));
        about.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri uri = null;
        try {
            uri = files.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, about);
            if (uri == null) return null;
            try (InputStream in = new FileInputStream(file); OutputStream out = files.openOutputStream(uri)) {
                byte[] part = new byte[1 << 18];
                int n;
                while ((n = in.read(part)) > 0) out.write(part, 0, n);
            }
            about.clear();
            about.put(MediaStore.MediaColumns.IS_PENDING, 0);
            files.update(uri, about, null, null);
            return uri.toString();
        } catch (Exception e) {
            if (uri != null) files.delete(uri, null, null);
            return null;
        }
    }
}
