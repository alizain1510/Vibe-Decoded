package board;

import java.util.List;

/** Command-line entry point: builds a board, works through it, prints a report. */
public class TaskApp {
    public static void main(String[] args) {
        TaskBoard board = new TaskBoard();
        board.addTask(new Bug("Login fails on empty password", 1));
        board.addTask(new Feature("Export to CSV", 3));
        board.addTask(new Bug("Typo on settings page", 5));

        Task next = board.takeNext();
        System.out.println("Working on: " + next.summary());
        board.undoLast();

        List<Task> report = board.byPriority();
        for (Task task : report) {
            System.out.println(task.summary());
        }
        System.out.println("Saved " + Storage.save(report) + " tasks");
    }
}
