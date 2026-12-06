import net.fag.reader.Library;
import java.io.File;
import java.io.FileInputStream;

/** Plain-JVM check of the Android archive reader: import a FAG export, load, verify. Usage: LibraryTest <archive.fagz> <workdir> */
public class LibraryTest {
    public static void main(String[] a) throws Exception {
        File work = new File(a[1]);
        Library lib = new Library(work);
        int n = lib.importZip(new FileInputStream(a[0]), null);
        check(n > 0, "first import");
        check(lib.importZip(new FileInputStream(a[0]), null) == 0, "re-import detected");   // same archive twice
        lib.load();
        check(n == lib.stories.size(), "story count " + n + " vs " + lib.stories.size());
        for (Library.Story s : lib.stories.values()) check(s.html().isFile(), "missing html " + s.htmlPath);
        int nested = 0;
        for (Library.Folder f : lib.tree()) if (f.depth > 0) nested++;
        check(nested >= 1, "nested folders preserved");
        check(!lib.groups.isEmpty(), "groups present");
        System.out.println("OK stories=" + n + " folders=" + lib.folders.size() + " nested=" + nested + " groups=" + lib.groups.values());
    }
    static void check(boolean c, String m) { if (!c) { System.out.println("FAIL " + m); System.exit(1); } }
}
