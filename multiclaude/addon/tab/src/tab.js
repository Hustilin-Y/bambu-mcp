/* What every screen of the tab shares, through one Preact context: api (the shell's: request, view, onState),
 * host (the chat page's: file, back), actions (presses and their waits), pictures (the picture store), state
 * (the newest pushed state), toast(text), go(segment) and open(kind, id) (the detail). */
import { createContext } from "preact";

export const Tab = createContext(null);
