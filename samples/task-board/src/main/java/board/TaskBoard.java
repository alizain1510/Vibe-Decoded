package board;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.Stack;

/** Holds tasks in arrival order, remembers what was done, and can undo. */
public class TaskBoard {
    private final Queue<Task> incoming = new ArrayDeque<>();
    private final Stack<Task> history = new Stack<>();
    private final Map<String, Task> byTitle = new HashMap<>();
    private final Set<String> seenTitles = new HashSet<>();

    public boolean addTask(Task task) {
        if (seenTitles.contains(task.getTitle())) {
            return false;
        }
        seenTitles.add(task.getTitle());
        byTitle.put(task.getTitle(), task);
        incoming.offer(task);
        return true;
    }

    public Task takeNext() {
        Task task = incoming.poll();
        if (task != null) {
            history.push(task);
        }
        return task;
    }

    public void undoLast() {
        if (!history.isEmpty()) {
            incoming.offer(history.pop());
        }
    }

    public List<Task> byPriority() {
        List<Task> all = new ArrayList<>(byTitle.values());
        Collections.sort(all);
        return all;
    }

    public int totalHours(List<Task> tasks, int index) {
        if (index >= tasks.size()) {
            return 0;
        }
        return tasks.get(index).estimateHours() + totalHours(tasks, index + 1);
    }
}
