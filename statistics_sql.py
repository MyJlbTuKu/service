COUNT_READY = "SELECT COUNT(*) AS completed_count\nFROM requests r JOIN statuses s ON s.id=r.status_id\nWHERE s.code='ready'"
AVERAGE_HOURS = "SELECT ROUND(AVG(TIMESTAMPDIFF(MINUTE, r.created_at,\n    r.completed_at))/60.0, 2) AS avg_hours\nFROM requests r JOIN statuses s ON s.id=r.status_id\nWHERE s.code='ready' AND r.completed_at >= r.created_at"
FAULT_COUNTS = 'SELECT f.name AS fault_type, COUNT(r.id) AS request_count\nFROM fault_types f LEFT JOIN requests r ON r.fault_type_id=f.id\nGROUP BY f.id, f.name ORDER BY request_count DESC'
