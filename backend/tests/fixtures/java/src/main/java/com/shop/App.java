package com.shop;

public class App {
    public static void main(String[] args) {
        Inventory inventory = new Inventory();
        inventory.addItem("pen", 3);
        Shape circle = new Circle(2.0);
        System.out.println(circle.describe());
        System.out.println(Inventory.countDown(3));
    }
}
