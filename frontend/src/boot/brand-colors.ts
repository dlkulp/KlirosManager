import { setCssVar } from "quasar";
import { defineBoot } from "#q-app";
import { getLentRange, isDateInRange, getPaschaltideRange, getPentecostRange, getPalmSundayRange, dateStripYear } from "@/helpers/helpers";

export const colors = {
    red: "#C62727",
    blue: "#304ffe",
    purple: "#aa00ff",
    green: "#00c858",
    gold: "#ffab00"
};

const todayDate: Date = new Date();
const currYear = todayDate.getFullYear();

export default defineBoot(() => {
  // Feasts in Red
  if (
    isDateInRange(todayDate, {start: `11/15/${currYear}`, end: `12/24/${currYear}`}) || // Nativity Fast
    isDateInRange(todayDate, {start: `12/25/${currYear}`, end: `01/14/${currYear+1}`}) || // Nativity (usually white, but not a great color for the screen)
    isDateInRange(todayDate, getPaschaltideRange(currYear)) // Paschaltide is also white, but red is a better color for the screen
  )
    setCssVar("primary", colors.red);

  // Feasts in Blue
  else if (isDateInRange(todayDate, {start: `08/01/${currYear}`, end: `08/15/${currYear}`})) // Dormition Fast
    setCssVar("primary", colors.blue);

  // Feasts in Purple
  else if (isDateInRange(todayDate, getLentRange(currYear))) // Lent
    setCssVar("primary", colors.purple);

  // Feasts in Green
  else if (
    isDateInRange(todayDate, getPentecostRange(currYear)) || // Pentecost
    isDateInRange(todayDate, getPalmSundayRange(currYear)) // Palm Sunday
  )
    setCssVar("primary", colors.green);

  // Feasts in Gold
  else
    setCssVar("primary", colors.gold);
});
