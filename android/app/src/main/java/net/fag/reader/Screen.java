package net.fag.reader;

import android.content.Context;
import android.content.Intent;
import android.view.View;

/** One page of the app (a section root or a detail view). Screens are identified by a route string so the back stack
 *  survives rotation and process recreation. */
abstract class Screen {
    final MainActivity a;
    final String route;
    View view;

    Screen(MainActivity a, String route) {
        this.a = a;
        this.route = route;
    }

    Context ctx() { return a; }

    App app() { return App.get(a); }

    abstract View build();

    abstract String title();

    /** Library or queue data changed; refresh what is shown (called on the UI thread, throttled). */
    void refresh() { }

    /** The screen is about to be replaced or the activity paused. */
    void onHide() { }

    /** Handle back inside the screen (e.g. close a search); return true when consumed. */
    boolean onBack() { return false; }

    void onResult(int request, int result, Intent data) { }

    long arg() {
        int i = route.indexOf(':');
        try { return i < 0 ? 0 : Long.parseLong(route.substring(i + 1)); } catch (NumberFormatException e) { return 0; }
    }

    String sarg() {
        int i = route.indexOf(':');
        return i < 0 ? "" : route.substring(i + 1);
    }
}
