import { helper } from "./helper";
import { gone } from "./missing";
import { util } from "@/util";
import { nope } from "@/nope";
import "./styles.css";
import Widget from "./Widget.vue";

export async function load(name: string) {
  const plugin = await import(name);
  return [helper, gone, util, nope, Widget, plugin];
}
