package board;

import java.io.FileWriter;
import java.io.IOException;
import java.util.List;

/** Writes the report to a text file. */
final class Storage {
    private static final String FILE = "tasks.txt";

    private Storage() {
    }

    static int save(List<Task> tasks) {
        int written = 0;
        try (FileWriter out = new FileWriter(FILE)) {
            for (Task task : tasks) {
                out.write(task.summary() + System.lineSeparator());
                written++;
            }
        } catch (IOException e) {
        }
        return written;
    }
}
