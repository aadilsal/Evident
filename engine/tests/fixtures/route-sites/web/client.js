import axios from "axios";

export const createItem = (item) => axios.post("/api/items", item);
