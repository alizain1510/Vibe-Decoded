package board;

/** Anything that can be estimated. */
interface Estimable {
    int estimateHours();
}

/** A unit of work on the board. */
public abstract class Task implements Estimable, Comparable<Task> {
    private final String title;
    protected final int priority;

    protected Task(String title, int priority) {
        this.title = title;
        this.priority = priority;
    }

    public String getTitle() {
        return title;
    }

    public abstract String kind();

    public String summary() {
        return "[" + kind() + "] " + title + " (priority " + priority + ", " + estimateHours() + "h)";
    }

    @Override
    public int compareTo(Task other) {
        return Integer.compare(priority, other.priority);
    }
}

class Bug extends Task {
    Bug(String title, int priority) {
        super(title, priority);
    }

    @Override
    public String kind() {
        return "bug";
    }

    @Override
    public int estimateHours() {
        return priority <= 2 ? 4 : 2;
    }
}

class Feature extends Task {
    Feature(String title, int priority) {
        super(title, priority);
    }

    @Override
    public String kind() {
        return "feature";
    }

    @Override
    public int estimateHours() {
        return 8 * priority;
    }
}
