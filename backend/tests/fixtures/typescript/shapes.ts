// TypeScript fixture. Line numbers are asserted in tests.
import { log } from "./logger";

export interface Drawable {
  draw(scale: number): string;
}

@sealed
export abstract class Shape implements Drawable {
  private cache: Map<string, number> = new Map();
  protected readonly tags: string[] = [];

  constructor(public name: string) {}

  abstract area(): number;

  draw(scale: number = 1): string {
    return `${this.name} x${scale}`;
  }
}

export class Circle extends Shape {
  constructor(private radius: number) {
    super("circle");
  }

  @log
  override area(): number {
    return Math.PI * this.radius ** 2;
  }
}

export class Square extends Shape {
  constructor(private side: number) {
    super("square");
  }

  override area(): number {
    return this.side * this.side;
  }
}

export const totalArea = async (shapes: Shape[]): Promise<number> => {
  let total = 0;
  for (const s of shapes) {
    total += s.area();
  }
  return total;
};
