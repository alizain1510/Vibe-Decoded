package com.shop;

/** Something with an area. */
public interface Shape {
    double area();

    default String describe() {
        return "Shape with area " + area();
    }
}

abstract class BaseShape implements Shape {
    protected final String name;

    protected BaseShape(String name) {
        this.name = name;
    }

    public abstract double area();

    @Override
    public String describe() {
        return name + " with area " + area();
    }
}

class Circle extends BaseShape {
    private final double radius;

    Circle(double radius) {
        super("circle");
        this.radius = radius;
    }

    @Override
    public double area() {
        return Math.PI * radius * radius;
    }
}

class Square extends BaseShape {
    private final double side;

    Square(double side) {
        super("square");
        this.side = side;
    }

    @Override
    public double area() {
        return side * side;
    }
}
