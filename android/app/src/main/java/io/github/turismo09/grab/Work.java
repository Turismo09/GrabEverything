package io.github.turismo09.grab;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;
import android.os.PowerManager;

// keeps android from stopping Grab while it's working and you're in another app
public class Work extends Service {
    private static final String CHANNEL = "work";
    private static boolean running;
    private PowerManager.WakeLock awake;

    static synchronized void set(Context context, int busy) {
        Intent intent = new Intent(context, Work.class).putExtra("busy", busy);
        try {
            if (busy > 0) {
                context.startForegroundService(intent);
                running = true;
            } else if (running) {
                running = false;
                context.startService(intent);
            }
        } catch (RuntimeException e) {
            // not allowed right now. the work goes on, android just might stop it
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        int busy = intent == null ? 0 : intent.getIntExtra("busy", 0);
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Working", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        Notification note = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.small)
                .setContentTitle(busy == 1 ? "Working on 1 file" : "Working on " + busy + " files")
                .setContentIntent(open)
                .setOngoing(true)
                .build();
        try {
            startForeground(1, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } catch (RuntimeException e) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (busy == 0) {
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
        } else if (awake == null) {
            awake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Grab:work");
            awake.acquire(6 * 60 * 60 * 1000L);
        }
        return START_NOT_STICKY;
    }

    @Override
    public void onTimeout(int id, int type) {  // android only allows 6 hours a day
        stopSelf();
    }

    @Override
    public void onDestroy() {
        if (awake != null && awake.isHeld()) awake.release();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
