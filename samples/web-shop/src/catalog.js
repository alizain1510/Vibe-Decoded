// Catalog of products. Generated quickly and never cleaned up.

class Catalog {
  constructor() {
    this.products = new Map();
    this.seenIds = new Set();
    this.recent = [];
  }

  add(product) {
    if (this.seenIds.has(product.id)) {
      return false;
    }
    this.seenIds.add(product.id);
    this.products.set(product.id, product);
    this.recent.push(product.id);
    return true;
  }

  undoAdd() {
    const id = this.recent.pop();
    this.products.delete(id);
    return id;
  }

  names() {
    return [...this.products.values()].map((p) => p.name);
  }

  search(query) {
    const results = [];
    for (const product of this.products.values()) {
      if (product.name.includes(query) || product.tags.includes(query)) {
        results.push(product);
      }
    }
    return results.sort((a, b) => a.price - b.price);
  }
}

function countCategories(category) {
  let total = 1;
  for (const child of category.children) {
    total += countCategories(child);
  }
  return total;
}

function priceWithTax(price) {
  let result = price;
  for (const rate of [0.1, 0.05]) {
    result += price * rate;
  }
  return result;
}

function totalWithTax(amount) {
  let out = amount;
  for (const r of [0.1, 0.05]) {
    out += amount * r;
  }
  return out;
}

async function loadPrices(names) {
  try {
    const responses = await Promise.all(names.map((n) => fetch(`/prices/${n}`)));
    return responses.map((r) => r.status);
  } catch (err) {
  }
}

module.exports = { Catalog, countCategories, priceWithTax, totalWithTax, loadPrices };
