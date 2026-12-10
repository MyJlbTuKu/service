USE repair_db;

SELECT COUNT(*) AS completed_count
FROM requests r JOIN statuses s ON s.id=r.status_id
WHERE s.code='ready';

SELECT ROUND(AVG(TIMESTAMPDIFF(MINUTE, r.created_at,
    r.completed_at))/60.0, 2) AS avg_hours
FROM requests r JOIN statuses s ON s.id=r.status_id
WHERE s.code='ready' AND r.completed_at >= r.created_at;

SELECT f.name AS fault_type, COUNT(r.id) AS request_count
FROM fault_types f LEFT JOIN requests r ON r.fault_type_id=f.id
GROUP BY f.id, f.name ORDER BY request_count DESC;
