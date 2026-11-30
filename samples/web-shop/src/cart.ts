// Shopping cart, written in TypeScript.
export interface Priced {
  price(): number;
}

export abstract class LineItem implements Priced {
  protected quantity: number = 1;

  constructor(public readonly name: string) {}

  abstract price(): number;

  describe(): string {
    return `${this.name} x${this.quantity}`;
  }
}

export class Book extends LineItem {
  constructor(name: string, private cost: number) {
    super(name);
  }

  override price(): number {
    return this.cost * this.quantity;
  }
}

export class Download extends LineItem {
  private static readonly FLAT_FEE = 2;

  override price(): number {
    return Download.FLAT_FEE;
  }
}

export class Cart {
  private items: LineItem[] = [];
  private waiting: string[] = [];
  private totals: Map<string, number> = new Map();

  add(item: LineItem): void {
    this.items.push(item);
    this.totals.set(item.name, item.price());
  }

  queueGift(name: string): string | undefined {
    this.waiting.push(name);
    return this.waiting.shift();
  }

  total(): number {
    return this.items.reduce((sum, item) => sum + item.price(), 0);
  }
}
