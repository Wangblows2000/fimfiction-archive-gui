package net.fag.core;

import org.junit.Test;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.*;

/** Portability: the desktop's own example theme file imports on Android unchanged, and Android's export of it
 *  is written to build/ so the desktop test (tests/test_themes.py) can import it back. */
public class DesktopThemeTest {
    @Test
    public void desktopExampleThemeImports() throws Exception {
        File src = new File("../../assets/themes/midnight-library.fagtheme");
        assertTrue("desktop example theme present: " + src.getAbsolutePath(), src.isFile());
        File dir = Files.createTempDirectory("fagthemes").toFile();
        Themes.Store store = new Themes.Store(dir);
        List<String> warn = new ArrayList<>();
        String id;
        try (FileInputStream in = new FileInputStream(src)) { id = store.importPackage(in, Themes.HEADER_CHECK, warn); }
        assertEquals("midnight-library", id);
        assertTrue("no warnings: " + warn, warn.isEmpty());
        Map<String, Object> t = store.get(id);
        assertEquals("Midnight Library", Json.str(t, "name"));
        assertEquals("#141a2b", Json.str(Json.obj(t, "app"), "bg"));
        assertEquals("#c8943a", Json.str(Json.obj(t, "app"), "accent"));
        assertEquals("#f3ead6", Json.str(Json.obj(t, "reader"), "page_bg"));
        assertEquals("assets/background.jpg", Json.str(Json.obj(t, "reader"), "bg_image"));
        assertTrue(store.assetFile(id, "assets/background.jpg").isFile());
        assertTrue(store.assetFile(id, "assets/logo-app.png").isFile());
        assertTrue(store.assetFile(id, "assets/logo-reader.png").isFile());
        // built-in ids and names match the desktop
        assertEquals("Fimfiction Light", Json.str(store.get("fimfiction-light"), "name"));
        assertEquals("Fimfiction Dark", Json.str(store.get("fimfiction-dark"), "name"));
        File out = new File("build/android-exported-midnight-library.fagtheme");
        out.getParentFile().mkdirs();
        try (FileOutputStream o = new FileOutputStream(out)) { o.write(store.export(id)); }
    }
}
