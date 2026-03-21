#!/bin/bash

set -euo pipefail

sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin yes/' /etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication yes/' /etc/ssh/sshd_config

a2enmod cgi >/dev/null 2>&1 || true
chmod +x /usr/lib/cgi-bin/cmd.sh /usr/lib/cgi-bin/upload.sh || true

chown -R victim:victim /home/victim/confidential
chmod 0750 /home/victim/confidential
chmod 0640 /home/victim/confidential/secrets.txt /home/victim/confidential/internal_doc.txt
