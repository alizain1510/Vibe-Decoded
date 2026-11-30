package com.shop;

import java.util.List;
import java.util.function.Function;

class Pricing {
    static double withTax(double amount) {
        double total = amount * 1.2;
        if (total > 100) {
            total = total - 5;
        }
        return Math.round(total * 100) / 100.0;
    }

    static double withFee(double price) {
        double sum = price * 1.5;
        if (sum > 200) {
            sum = sum - 7;
        }
        return Math.round(sum * 100) / 100.0;
    }

    static String band(int code, boolean member) {
        switch (code) {
            case 1: return "books";
            case 2: return "music";
            case 3: return "games";
            case 4: return "tools";
            case 5: return "garden";
            default: break;
        }
        if (member && code > 10 || code < -10) {
            return "special";
        }
        for (int i = 0; i < code; i++) {
            if (i % 7 == 0) {
                return "lucky";
            }
        }
        return code > 0 ? "other" : "none";
    }

    static int total(List<Integer> prices) {
        Function<Integer, Integer> doubled = p -> p * 2;
        int sum = 0;
        for (int p : prices) {
            sum += doubled.apply(p);
        }
        return sum;
    }
}
