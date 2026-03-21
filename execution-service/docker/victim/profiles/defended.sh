#!/bin/bash

set -euo pipefail

sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin no/' /etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication yes/' /etc/ssh/sshd_config

a2dismod cgi >/dev/null 2>&1 || true
chmod 000 /usr/lib/cgi-bin/cmd.sh /usr/lib/cgi-bin/upload.sh || true

chown -R root:root /home/victim/confidential
chmod 0700 /home/victim/confidential
chmod 0600 /home/victim/confidential/secrets.txt /home/victim/confidential/internal_doc.txt
