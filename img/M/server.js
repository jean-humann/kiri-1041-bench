const express = require('express'); const app = express();
app.get('/', (_q, r) => r.send('ok ' + require('fs').readFileSync('/app/stamp.txt','utf8')));
app.listen(8080);
