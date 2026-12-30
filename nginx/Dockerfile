FROM nginx:1.27-alpine

# Copy Nginx configuration and staging SSL certificates
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY ssl/ /etc/nginx/ssl/

EXPOSE 80 443

CMD ["nginx", "-g", "daemon off;"]
