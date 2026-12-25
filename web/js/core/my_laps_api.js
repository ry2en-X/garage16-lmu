// core/my_laps_api.js — V1.1: your driven laps and your reference laps (server/api/v1/my_laps.py).
import { apiRequest } from "./api.js";

export const myLapsApi = {
  lapCounts: () => apiRequest("/api/v1/drivers/me/lap-counts", { auth: true }),
  references: (trackName, carModel) => apiRequest("/api/v1/reference-laps", { auth: true, params: { track_name: trackName, car_model: carModel } }),
  setReference: (lapId, trackName, carModel) =>
    apiRequest("/api/v1/reference-laps", { method: "PUT", auth: true, body: { lap_id: lapId, track_name: trackName, car_model: carModel } }),
  deleteReference: (trackName, carModel) =>
    apiRequest("/api/v1/reference-laps", { method: "DELETE", auth: true, params: { track_name: trackName, car_model: carModel } }),
};
