// core/training_api.js — V1.0.5 WP-G: the calls of the set-up diary, the goals and the training
// history (server/api/v1/notes_goals.py). Kept apart from api.js so that file stays as it is.
import { apiRequest } from "./api.js";

export const trainingApi = {
  sessionNote: (lapId) => apiRequest("/api/v1/stints/session-note", { auth: true, params: { lap_id: lapId } }),
  saveSessionNote: (lapId, setupName, text) =>
    apiRequest("/api/v1/stints/session-note", { method: "PUT", auth: true, body: { lap_id: lapId, setup_name: setupName || null, text: text || null } }),
  deleteSessionNote: (lapId) => apiRequest("/api/v1/stints/session-note", { method: "DELETE", auth: true, params: { lap_id: lapId } }),
  goals: () => apiRequest("/api/v1/goals", { auth: true }),
  saveGoal: ({ trackName, carModel, targetTime, sectorTimes }) =>
    apiRequest("/api/v1/goals", {
      method: "PUT", auth: true,
      body: { track_name: trackName, car_model: carModel, target_time: targetTime ?? null, sector_times: sectorTimes || null },
    }),
  deleteGoal: (trackName, carModel) =>
    apiRequest("/api/v1/goals", { method: "DELETE", auth: true, params: { track_name: trackName, car_model: carModel } }),
  history: ({ trackName, carModel, driverId }) =>
    apiRequest("/api/v1/training/history", { auth: true, params: { track_name: trackName, car_model: carModel, driver_id: driverId } }),
};
