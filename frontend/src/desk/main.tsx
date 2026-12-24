import { backend } from "#backend";
import { start } from "../shared/start";
import { Desk } from "./Desk";
import "./page.css";

start(<Desk backend={backend} />);
