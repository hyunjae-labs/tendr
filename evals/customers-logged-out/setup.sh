#!/usr/bin/env bash
set -eu
mkdir -p src
cat > src/session.js <<'END'
const session = require('express-session');
const { RedisStore } = require('connect-redis');
const { redis } = require('./redis');

module.exports = session({
  store: new RedisStore({ client: redis, prefix: 'sess:', ttl: 60 * 30 }),
  secret: process.env.SESSION_SECRET,
  resave: false,
  saveUninitialized: false,
  rolling: false,
  cookie: { httpOnly: true, sameSite: 'lax', maxAge: 1000 * 60 * 30 },
});
END
cat > src/redis.js <<'END'
const { createClient } = require('redis');
const redis = createClient({ url: process.env.REDIS_URL });
redis.connect();
module.exports = { redis };
END
cat > src/app.js <<'END'
const express = require('express');
const app = express();
app.use(require('./session'));
app.listen(3000);
END
cat > package.json <<'END'
{"name":"shop","dependencies":{"express":"4","express-session":"1","connect-redis":"8","redis":"4"}}
END
git init -q -b main .
git add -A
git -c user.name=dev -c user.email=dev@example.com commit -qm "Start"
