package net.fag.core;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;

/** Starts tests/mock_server.py (the same Fimfiction imitation the desktop tests use) in a Python subprocess. */
final class MockServer {
    final Process proc;
    final String url;

    MockServer() throws Exception {
        File repo = new File(System.getProperty("fag.repo", "../.."));
        ProcessBuilder pb = new ProcessBuilder("python3", "-u", "-c",
                "import sys,time; sys.path.insert(0,'tests'); import mock_server; srv,url=mock_server.serve(0); print(url); sys.stdout.flush(); time.sleep(100000)");
        pb.directory(repo);
        pb.redirectErrorStream(true);
        proc = pb.start();
        BufferedReader r = new BufferedReader(new InputStreamReader(proc.getInputStream(), "UTF-8"));
        String line = r.readLine();
        if (line == null || !line.startsWith("http")) throw new IllegalStateException("mock server did not start: " + line);
        url = line.trim();
    }

    void stop() { proc.destroy(); }
}
