package com.shop;

import java.util.List;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/products")
public class ProductController {
    private final Inventory inventory = new Inventory();

    @GetMapping
    public List<String> list() {
        return inventory.sorted();
    }

    @GetMapping("/{name}")
    public int stock(@PathVariable String name) {
        return inventory.find(inventory.sorted(), name);
    }

    @PostMapping(value = "/{name}")
    public void create(@PathVariable String name) {
        inventory.addItem(name, 1);
    }

    @RequestMapping(value = "/reset", method = RequestMethod.DELETE)
    public void reset() {
        try {
            inventory.load("0");
        } catch (RuntimeException e) {
            // ignored on purpose
        }
    }
}
