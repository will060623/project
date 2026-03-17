#!/bin/bash

set -euo pipefail

CGI_ENABLED="${1:?cgi_enabled}"
SSH_ROOT_LOGIN="${2:?ssh_root_login}"
SSH_PASSWORD_AUTH="${3:?ssh_password_auth}"

if [[ "$CGI_ENABLED" == "true" ]]; then
  a2enmod cgi >/dev/null 2>&1 || true
  chmod +x /usr/lib/cgi-bin/cmd.sh /usr/lib/cgi-bin/upload.sh || true
else
  a2dismod cgi >/dev/null 2>&1 || true
  chmod 000 /usr/lib/cgi-bin/cmd.sh /usr/lib/cgi-bin/upload.sh || true
fi

if [[ "$SSH_ROOT_LOGIN" == "true" ]]; then
  sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin yes/' /etc/ssh/sshd_config
else
  sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin no/' /etc/ssh/sshd_config
fi

if [[ "$SSH_PASSWORD_AUTH" == "true" ]]; then # pragma: allowlist secret
  sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication yes/' /etc/ssh/sshd_config # pragma: allowlist secret
else
  sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config # pragma: allowlist secret
fi

if pgrep -x sshd >/dev/null 2>&1; then
  pkill -HUP sshd || true
fi

apachectl graceful >/dev/null 2>&1 || apachectl restart >/dev/null 2>&1 || true
