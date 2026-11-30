#pragma once

#include <string>
#include <vector>

/** A shape that knows its own area. */
class Shape {
public:
    virtual ~Shape() = default;
    virtual double area() const = 0;
    virtual std::string name() const { return "shape"; }

protected:
    int id_ = 0;
};

class Circle : public Shape {
public:
    explicit Circle(double r);
    double area() const override;
    std::string name() const override { return "circle"; }

private:
    double radius_;
};

struct Square : Shape {
    double side = 1.0;
    double area() const override { return side * side; }
};

template <typename T>
class Stack {
public:
    void push(const T& value) { items_.push_back(value); }
    T pop() {
        T top = items_.back();
        items_.pop_back();
        return top;
    }
    bool empty() const { return items_.empty(); }

private:
    std::vector<T> items_;
};

template <typename T>
T largest(const std::vector<T>& values) {
    T best = values.front();
    for (const T& v : values) {
        if (v > best) {
            best = v;
        }
    }
    return best;
}
