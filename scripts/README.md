# Confidential Containers Operator Airgap Deployment Scripts

This directory contains automated scripts for deploying the Confidential Containers Operator in airgapped environments using JFrog Artifactory as the private container registry.

## 📋 Table of Contents

- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Scripts Description](#scripts-description)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Usage Examples](#usage-examples)
- [Advanced Usage](#advanced-usage)
- [Troubleshooting](#troubleshooting)
- [Production Deployment](#production-deployment)

## 🎯 Overview

These scripts automate the complete airgap deployment process:

1. **Building Phase** (Internet-connected environment):
   - Build all required container images
   - Pull external dependencies
   - Package everything into a portable bundle

2. **Deployment Phase** (Airgapped environment):
   - Load images to JFrog Artifactory
   - Deploy the operator with updated image references
   - Verify successful deployment

## 🛠️ Prerequisites

### Internet-Connected Environment (Build Phase)
- **Docker** (20.10+) with daemon running
- **Git** for repository cloning
- **Make** and **Go 1.23+** for building
- **kubectl** configured (for testing)
- **Python 3.8+** (for Python script) with packages:
  ```bash
  pip install docker pyyaml requests
  ```
- **JFrog CLI** (optional, for advanced operations)
- **Minimum 10GB disk space**

### Airgapped Environment (Deploy Phase)
- **Kubernetes cluster** with containerd runtime
- **JFrog Artifactory** accessible from cluster nodes
- **kubectl** configured for target cluster
- **Docker** or compatible runtime
- **Python 3.8+** (for Python deployment script)

## 📁 Scripts Description

| File | Type | Purpose |
|------|------|---------|
| `airgap-bundle-builder.sh` | Bash | Complete automation script with environment variable configuration |
| `airgap_manager.py` | Python | Advanced script with YAML configuration and API integration |
| `airgap-config.yaml` | YAML | Configuration file for Python script |
| `setup.sh` | Bash | Script setup and usage examples |

## 🚀 Quick Start

### 1. Initial Setup
```bash
# Make scripts executable
./setup.sh

# Choose your approach: Bash or Python
```

### 2. Configure JFrog Artifactory Access

**For Bash Script (Environment Variables):**
```bash
export ARTIFACTORY_URL="https://artifactory.yourcompany.com"
export REGISTRY_HOST="artifactory.yourcompany.com"
export ARTIFACTORY_USERNAME="your-username"
export ARTIFACTORY_PASSWORD="your-password"
# OR use API key (recommended)
export ARTIFACTORY_API_KEY="your-api-key"
```

**For Python Script (Configuration File):**
```bash
# Edit the configuration file
cp airgap-config.yaml my-config.yaml
vim my-config.yaml
```

### 3. Build Airgap Bundle
```bash
# Bash approach
./airgap-bundle-builder.sh build

# Python approach
python airgap_manager.py build --config-file my-config.yaml
```

### 4. Deploy in Airgapped Environment
```bash
# Transfer the bundle to airgapped environment
# Then deploy:

# Bash approach
./airgap-bundle-builder.sh deploy ./confidential-containers-operator-airgap-v0.15.0.tar.gz

# Python approach
python airgap_manager.py deploy --bundle ./confidential-containers-operator-airgap-v0.15.0.tar.gz
```

## ⚙️ Configuration

### Environment Variables (Bash Script)

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ARTIFACTORY_URL` | ✅ | - | JFrog Artifactory base URL |
| `REGISTRY_HOST` | ✅ | - | Registry hostname (without protocol) |
| `ARTIFACTORY_USERNAME` | ✅ | - | Artifactory username |
| `ARTIFACTORY_PASSWORD` | ⚠️ | - | Artifactory password (or use API key) |
| `ARTIFACTORY_API_KEY` | ⚠️ | - | Artifactory API key (preferred) |
| `CC_OPERATOR_VERSION` | ❌ | v0.15.0 | Operator version to build |
| `KATA_VERSION` | ❌ | 3.19.1 | Kata Containers version |
| `ENABLE_PEERPODS` | ❌ | false | Enable Peer Pods support |
| `ENABLE_ENCLAVE_CC` | ❌ | false | Enable Enclave CC support |
| `WORK_DIR` | ❌ | ./airgap-build | Build workspace directory |

### YAML Configuration (Python Script)

```yaml
# JFrog Artifactory Configuration
artifactory_url: "https://artifactory.yourcompany.com"
artifactory_username: "your-username"
artifactory_password: "your-password"  # or use artifactory_api_key
artifactory_api_key: ""  # preferred over password

# Registry Configuration
registry_host: "artifactory.yourcompany.com"
registry_namespace: "confidential-containers"

# Feature Flags
enable_peerpods: false
enable_enclave_cc: false
```

## 📚 Usage Examples

### Example 1: Basic Deployment

**Step 1: Configure Environment**
```bash
# Set your Artifactory details
export ARTIFACTORY_URL="https://artifactory.mycompany.com"
export REGISTRY_HOST="artifactory.mycompany.com"
export ARTIFACTORY_USERNAME="ccoperator"
export ARTIFACTORY_API_KEY="AKCp8jQ8Q8..."
```

**Step 2: Build Bundle**
```bash
# Show current configuration
./airgap-bundle-builder.sh config

# Build the airgap bundle
./airgap-bundle-builder.sh build
```

**Step 3: Transfer and Deploy**
```bash
# In airgapped environment, extract bundle
tar -xzf confidential-containers-operator-airgap-v0.15.0.tar.gz
cd airgap-bundle

# Set environment for deployment
export REGISTRY="artifactory.mycompany.com"
export ARTIFACTORY_USERNAME="ccoperator"
export ARTIFACTORY_PASSWORD="your-password"

# Load images and deploy
./scripts/load-images.sh
./scripts/deploy-operator.sh
```

### Example 2: Python Script with Configuration File

**Step 1: Configure YAML File**
```yaml
# my-production-config.yaml
artifactory_url: "https://artifactory.prod.mycompany.com"
artifactory_username: "prod-cc-operator"
artifactory_api_key: "AKCp8jQ8Q8..."
registry_host: "artifactory.prod.mycompany.com"
registry_namespace: "confidential-containers"
target_namespace: "cc-system"
enable_peerpods: true
```

**Step 2: Build and Deploy**
```bash
# Build bundle
python airgap_manager.py build --config-file my-production-config.yaml

# In airgapped environment
python airgap_manager.py deploy --bundle ./confidential-containers-operator-airgap-v0.15.0.tar.gz --config-file my-production-config.yaml

# Validate deployment
python airgap_manager.py validate --config-file my-production-config.yaml
```

### Example 3: Multi-Architecture Build

```bash
# Enable additional features
export ENABLE_PEERPODS="true"
export ENABLE_ENCLAVE_CC="true"

# Build with custom workspace
export WORK_DIR="/tmp/cc-build"
export BUNDLE_DIR="/tmp/cc-build/bundle"

./airgap-bundle-builder.sh build
```

### Example 4: Custom Component Versions

```bash
# Use specific component versions
export KATA_VERSION="3.18.0"
export COCO_CONTAINERD_VERSION="1.6.8.1"
export NYDUS_SNAPSHOTTER_VERSION="v0.14.0"

python airgap_manager.py build --output-config custom-versions.yaml
```

## 🔧 Advanced Usage

### Custom Registry Namespaces

For organizations with specific registry structures:

```bash
# Bash script
export REGISTRY_NAMESPACE="containers/confidential-containers"

# Python config
registry_namespace: "containers/confidential-containers"
```

### Selective Image Building

Build only specific components:

```bash
# Build only operator images (skip external dependencies)
cd operator
make docker-build IMG=your-registry.com/cc/operator:v0.15.0
make bundle-build BUNDLE_IMG=your-registry.com/cc/operator-bundle:v0.15.0
```

### Custom Kubernetes Configuration

```yaml
# Custom namespace and node labels
target_namespace: "my-cc-system"
worker_node_label: "workload=confidential"
deploy_timeout: "900s"
```

### Proxy Configuration

For environments requiring proxy access:

```bash
# Set proxy for Docker builds
export HTTP_PROXY="http://proxy.company.com:8080"
export HTTPS_PROXY="http://proxy.company.com:8080"
export NO_PROXY="localhost,127.0.0.1,artifactory.company.com"

# Run build
./airgap-bundle-builder.sh build
```

## 🛠️ Troubleshooting

### Common Issues and Solutions

#### 1. Authentication Failures

**Problem:** `unauthorized: authentication required`

**Solution:**
```bash
# Test authentication manually
docker login artifactory.yourcompany.com -u your-username

# For JFrog CLI
jfrog rt ping --url=https://artifactory.yourcompany.com --user=your-username --password=your-password
```

#### 2. Image Build Failures

**Problem:** `make: *** [docker-build] Error 1`

**Solutions:**
```bash
# Check Docker daemon
docker info

# Verify Go version
go version

# Check repository state
cd operator && git status

# Clean and retry
make clean
docker system prune -f
```

#### 3. Network Connectivity Issues

**Problem:** `failed to resolve registry hostname`

**Solutions:**
```bash
# Test DNS resolution
nslookup artifactory.yourcompany.com

# Test HTTPS connectivity
curl -I https://artifactory.yourcompany.com

# Check firewall/proxy settings
```

#### 4. Kubernetes Deployment Issues

**Problem:** `error validating kubectl configuration`

**Solutions:**
```bash
# Test cluster connectivity
kubectl cluster-info
kubectl get nodes

# Check permissions
kubectl auth can-i create deployments --namespace=confidential-containers-system

# Verify node labels
kubectl get nodes --show-labels
```

### Debug Mode

Enable verbose logging:

```bash
# Bash script debug mode
set -x
./airgap-bundle-builder.sh build

# Python script with debug logging
python airgap_manager.py build --config-file config.yaml -v
```

### Validation Commands

Verify your deployment:

```bash
# Check operator status
kubectl get pods -n confidential-containers-system
kubectl logs -n confidential-containers-system deployment/cc-operator-controller-manager

# Verify runtime classes
kubectl get runtimeclass

# Test confidential container
kubectl run test-pod --image=busybox --runtime-class-name=kata --rm -it -- /bin/sh
```

## 🏭 Production Deployment

### Pre-Production Checklist

- [ ] **Registry Access**: Verify all cluster nodes can access Artifactory
- [ ] **Storage Requirements**: Ensure 8-10GB available in Artifactory
- [ ] **Network Policies**: Configure firewall rules for registry access
- [ ] **Authentication**: Use API keys instead of passwords
- [ ] **Backup Strategy**: Plan for bundle and configuration backup
- [ ] **Rollback Plan**: Document rollback procedures

### Production Configuration Example

```yaml
# production-config.yaml
cc_operator_version: "v0.15.0"
artifactory_url: "https://artifactory.prod.company.com"
artifactory_username: "svc-confidential-containers"
artifactory_api_key: "{{ vault_api_key }}"
registry_host: "artifactory.prod.company.com"
registry_namespace: "containers/confidential-containers"
target_namespace: "confidential-containers-system"
worker_node_label: "node-type=worker"
enable_peerpods: true
deploy_timeout: "900s"
```

### Security Considerations

1. **Credential Management**: Use external secret management
2. **Image Scanning**: Scan all images before deployment
3. **Network Segmentation**: Isolate confidential workloads
4. **RBAC**: Implement proper Kubernetes RBAC
5. **Audit Logging**: Enable comprehensive audit logs

### Monitoring and Maintenance

```bash
# Regular health checks
kubectl get ccruntime -A
kubectl get pods -n confidential-containers-system

# Update procedures
# 1. Build new bundle with updated versions
# 2. Test in staging environment
# 3. Deploy to production with rolling update strategy
```

## 📞 Support

### Log Collection

For support requests, collect these logs:

```bash
# Script execution logs
./airgap-bundle-builder.sh build 2>&1 | tee build.log

# Kubernetes logs
kubectl logs -n confidential-containers-system --all-containers=true > k8s.log
kubectl describe ccruntime > ccruntime.log

# System information
docker version > system-info.log
kubectl version >> system-info.log
```

### Version Information

Check versions of all components:

```bash
# Bash script
./airgap-bundle-builder.sh config

# Python script
python airgap_manager.py config

# Verify deployment versions
kubectl get deployment cc-operator-controller-manager -n confidential-containers-system -o jsonpath='{.spec.template.spec.containers[0].image}'
```

---

**Note**: These scripts implement the procedures documented in `AIRGAP_DEPLOYMENT_GUIDE.md`. For detailed technical information about the Confidential Containers Operator, refer to that guide and the official documentation.

**Version**: v0.15.0  
**Last Updated**: August 2025  
**Maintainer**: Confidential Containers Team
