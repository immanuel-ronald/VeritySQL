-- Run once, in a transaction, on an empty Phase 1 analytics schema.
SET LOCAL search_path = analytics;
CREATE TABLE regions (id int PRIMARY KEY, city text UNIQUE NOT NULL, state text NOT NULL);
CREATE TABLE customers (id int PRIMARY KEY, name text NOT NULL, email text UNIQUE NOT NULL, joined date NOT NULL);
CREATE TABLE addresses (id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers,
 region_id int NOT NULL REFERENCES regions, UNIQUE(customer_id,id));
CREATE TABLE suppliers (id int PRIMARY KEY, name text NOT NULL);
CREATE TABLE categories (id int PRIMARY KEY, name text UNIQUE NOT NULL);
CREATE TABLE products (id int PRIMARY KEY, name text NOT NULL, category_id int NOT NULL REFERENCES categories,
 supplier_id int NOT NULL REFERENCES suppliers, price numeric(12,2) NOT NULL CHECK(price>0));
CREATE TABLE inventory (product_id int PRIMARY KEY REFERENCES products, stock int NOT NULL CHECK(stock>=0));
CREATE TABLE employees (id int PRIMARY KEY, name text NOT NULL, region_id int NOT NULL REFERENCES regions);
CREATE TABLE coupons (id int PRIMARY KEY, code text UNIQUE NOT NULL, pct int NOT NULL CHECK(pct BETWEEN 1 AND 100));
CREATE TABLE orders (id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers, address_id int NOT NULL,
 employee_id int REFERENCES employees, coupon_id int REFERENCES coupons, placed date NOT NULL,
 status text NOT NULL CHECK(status IN ('completed','cancelled','pending','shipped')),
 total numeric(12,2) NOT NULL DEFAULT 0 CHECK(total>=0),
 FOREIGN KEY(customer_id,address_id) REFERENCES addresses(customer_id,id));
CREATE TABLE order_items (id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders,
 product_id int NOT NULL REFERENCES products, quantity int NOT NULL CHECK(quantity>0),
 unit_price numeric(12,2) NOT NULL CHECK(unit_price>0));
CREATE TABLE payments (id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders, paid date NOT NULL,
 method text NOT NULL, status text NOT NULL CHECK(status IN ('captured','failed')),
 amount numeric(12,2) NOT NULL CHECK(amount>0));
CREATE TABLE refunds (id int PRIMARY KEY, payment_id int NOT NULL REFERENCES payments,
 issued date NOT NULL, amount numeric(12,2) NOT NULL CHECK(amount>0));
CREATE TABLE shipments (id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders,
 carrier text NOT NULL, sent date NOT NULL, delivered date CHECK(delivered>=sent));
CREATE TABLE reviews (id int PRIMARY KEY, item_id int UNIQUE NOT NULL REFERENCES order_items,
 rating int NOT NULL CHECK(rating BETWEEN 1 AND 5), body text);

-- Seeded, session-local pseudo-random stream. Use a fixed PG major version for snapshots.
SELECT setseed(0.314159);
CREATE FUNCTION pg_temp.pick(n int) RETURNS int LANGUAGE SQL VOLATILE AS
'SELECT 1 + floor(random()*n)::int';
INSERT INTO regions VALUES (1,'Chennai','Tamil Nadu'),(2,'Bengaluru','Karnataka'),
 (3,'Mumbai','Maharashtra'),(4,'Pune','Maharashtra'),(5,'Delhi','Delhi'),
 (6,'Hyderabad','Telangana'),(7,'Mysuru','Karnataka'),(8,'Coimbatore','Tamil Nadu');
INSERT INTO customers SELECT i,
 (ARRAY['Asha','Riya','Arun','Isha','Noor','John','Sam','Anil'])[pg_temp.pick(8)]||' '||
 (ARRAY['Rao','Khan','Das','Roy','Paul','Dev','Shah','Singh'])[pg_temp.pick(8)],
 'shopper'||i||'@example.invalid',date '2022-01-01'+pg_temp.pick(700)
 FROM generate_series(1,10000) i;
INSERT INTO addresses SELECT i,1+(i-1)%10000,pg_temp.pick(8) FROM generate_series(1,13500) i;
INSERT INTO suppliers SELECT i,'Supplier '||i FROM generate_series(1,40) i;
INSERT INTO categories VALUES (1,'Books'),(2,'Audio'),(3,'Kitchen'),(4,'Fitness'),(5,'Office'),(6,'Garden');
INSERT INTO products SELECT i,c.name||' '||i,c.id,pg_temp.pick(40),49+pg_temp.pick(5000)
 FROM generate_series(1,1000) i JOIN categories c ON c.id=1+i%6 ORDER BY i;
INSERT INTO inventory SELECT i,pg_temp.pick(51)-1 FROM generate_series(1,1000) i;
INSERT INTO employees SELECT i,'Agent '||i,pg_temp.pick(8) FROM generate_series(1,60) i;
INSERT INTO coupons SELECT i,'SAVE'||(5*i),5*i FROM generate_series(1,5) i;
WITH buyers AS MATERIALIZED (
 SELECT i,pg_temp.pick(9600) buyer,pg_temp.pick(100) s FROM generate_series(1,50000) i
)
INSERT INTO orders(id,customer_id,address_id,employee_id,coupon_id,placed,status)
 SELECT i,buyer,buyer+CASE WHEN buyer<=3500 AND random()<0.4 THEN 10000 ELSE 0 END,
 CASE WHEN random()<0.8 THEN pg_temp.pick(60) END,
 CASE WHEN random()<0.3 THEN pg_temp.pick(5) END,
 date '2024-01-01'+pg_temp.pick(730)-1,
 CASE WHEN s<=80 THEN 'completed' WHEN s<=90 THEN 'cancelled' WHEN s<=95 THEN 'pending' ELSE 'shipped' END
 FROM buyers;
-- One through five lines per order, 15 lines per group of five.
WITH lines AS MATERIALIZED (
 SELECT i, (i-1)/15*5 + width_bucket((i-1)%15,ARRAY[0,1,3,6,10]) oid,
 pg_temp.pick(980) pid FROM generate_series(1,150000) i
)
INSERT INTO order_items SELECT i,oid,pid,pg_temp.pick(3),round(price*(90+pg_temp.pick(20))/100,2)
 FROM lines JOIN products ON products.id=pid ORDER BY i;
UPDATE orders o SET total=round(t.subtotal*(100-coalesce(c.pct,0))/100,2)
 FROM (SELECT order_id,sum(quantity*unit_price) subtotal FROM order_items GROUP BY order_id) t
 JOIN orders b ON b.id=t.order_id LEFT JOIN coupons c ON c.id=b.coupon_id WHERE o.id=t.order_id;
INSERT INTO payments
 SELECT id*3, id,placed,'UPI','captured',CASE WHEN id%7=0 THEN round(total/2,2) ELSE total END
 FROM orders WHERE status IN ('completed','shipped')
 UNION ALL SELECT id*3+1,id,placed,'card','captured',total-round(total/2,2)
 FROM orders WHERE status IN ('completed','shipped') AND id%7=0
 UNION ALL SELECT id*3+2,id,placed,'card','failed',total FROM orders WHERE id%11=0;
INSERT INTO refunds SELECT p.id*2+n,p.id,paid+7+n,
 CASE WHEN o.id%13=0 THEN round(amount/4,2) ELSE amount END
 FROM payments p JOIN orders o ON o.id=p.order_id
 CROSS JOIN LATERAL generate_series(1,CASE WHEN o.id%13=0 THEN 2 ELSE 1 END) n
 WHERE p.status='captured' AND o.status='completed' AND (o.id%13=0 OR o.id%37=0);
INSERT INTO shipments SELECT id*2+n,id,CASE WHEN id%3=0 THEN 'Air' ELSE 'Ground' END,
 placed+n,CASE WHEN status='completed' THEN placed+n+pg_temp.pick(5) END
 FROM orders CROSS JOIN LATERAL generate_series(1,CASE WHEN id%9=0 THEN 2 ELSE 1 END) n
 WHERE status IN ('completed','shipped') ORDER BY id,n;
INSERT INTO reviews SELECT i.id,i.id,pg_temp.pick(5),CASE WHEN i.id%2=0 THEN 'Verified purchase' END
 FROM order_items i JOIN orders o ON o.id=i.order_id WHERE o.status='completed' AND i.id%4=0 ORDER BY i.id;
CREATE INDEX ON orders(customer_id);
CREATE INDEX ON orders(placed);
CREATE INDEX ON order_items(order_id);
CREATE INDEX ON order_items(product_id);
CREATE INDEX ON payments(order_id);
CREATE INDEX ON refunds(payment_id);
CREATE INDEX ON shipments(order_id);
