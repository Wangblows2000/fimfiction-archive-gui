package net.fag.reader;

import org.junit.Assume;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.File;

import static org.junit.Assert.assertTrue;

/**
 * Optional: JVM-rendered screenshots of a real library. Runs only when {@code -Dfag.realFagz=FILE} names a .fagz
 * exported by the desktop app; the archive is imported through the app's own Import path, exactly as a user would.
 * Skipped otherwise (the default), so the normal test run never depends on downloaded stories.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class RealLibraryShotTest {
    @Test
    @Config(qualifiers = "w360dp-h640dp-xhdpi")
    public void phone() throws Exception {
        String p = System.getProperty("fag.realFagz", "");
        Assume.assumeTrue("set -Dfag.realFagz to a .fagz to run", !p.isEmpty() && new File(p).isFile());
        App app = (App) RuntimeEnvironment.getApplication();
        String r = MainActivity.importFile(app, new File(p));
        assertTrue(r, r.startsWith("Added "));
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        Shots.settle();
        assertTrue(Shots.shot(a, "phone-library").length() > 10000);
        String story = System.getProperty("fag.realStory", "");
        if (!story.isEmpty()) {
            a.select(0);
            a.push("story:" + story);
            Shots.settle();
            Shots.shot(a, "phone-story-details");
        }
    }
}
