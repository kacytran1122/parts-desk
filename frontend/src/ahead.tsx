// Both pages as plain HTML. scripts/build.mjs writes it into them, so that nobody waits for a script to see a page.
import { backend as backendOfThisSite } from "#backend";
import { renderToString } from "react-dom/server";
import { Desk } from "./desk/Desk";
import { Landing } from "./landing/Landing";

export const landing = () => renderToString(<Landing />);
export const desk = (backend = backendOfThisSite) => renderToString(<Desk backend={backend} />);
