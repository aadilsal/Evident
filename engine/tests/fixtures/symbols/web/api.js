import { makeHandler } from "handler-kit";

export function normal() {
  return 1;
}

export const arrow = () => 2;

export class Svc {
  refund() {
    return 3;
  }
}

const make = makeHandler();
make();

const key = process.argv[2];
exports[key] = normal;
