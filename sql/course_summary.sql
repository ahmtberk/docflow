-- PostgreSQL'de ders özeti. 1 yerine incelemek istediğin kullanıcı ID'sini yaz.
-- Uygulamada bu ID'yi giriş yapan kullanıcının oturumu belirler.
SELECT c.id, c.name, c.user_id,
       COUNT(d.id) AS document_count,
       CASE
           WHEN COUNT(d.page_count) < COUNT(d.id) THEN NULL
           ELSE COALESCE(SUM(d.page_count), 0)
       END AS total_pages
FROM courses AS c
LEFT JOIN documents AS d ON d.course_id = c.id
WHERE c.user_id = 1
GROUP BY c.id, c.name, c.user_id
ORDER BY c.id DESC;

-- Sorgu planını görmek için SELECT'in başına EXPLAIN (ANALYZE, BUFFERS) ekle.
-- Küçük tablolarda PostgreSQL indeks yerine tüm satırları okuyabilir.
