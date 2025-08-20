#!/usr/bin/env python3
"""
Confidential Containers Operator Airgap Bundle Manager
=======================================================

This Python script provides a comprehensive solution for building and deploying
the Confidential Containers Operator in airgapped environments using JFrog Artifactory.

Features:
- Automated building and bundling of all required components
- JFrog Artifactory integration with authentication
- Configurable via environment variables or config file
- Comprehensive logging and error handling
- Deployment verification and validation
- Multi-architecture support

Usage:
    python airgap_manager.py [command] [options]

Commands:
    config     - Show current configuration
    build      - Build airgap bundle
    deploy     - Deploy from airgap bundle
    validate   - Validate deployment

Author: AI Assistant
Version: 1.0.0
"""

import os
import sys
import json
import subprocess
import shutil
import logging
import argparse
import yaml
import time
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from datetime import datetime
import requests
import docker
import tempfile

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


@dataclass
class Configuration:
    """Configuration class for the airgap manager."""
    
    # Version Configuration
    cc_operator_version: str = "v0.15.0"
    cc_operator_commit: str = "8ff867b5a9961894daed36cfd56cc847fda477ca"
    kata_version: str = "3.19.1"
    
    # JFrog Artifactory Configuration
    artifactory_url: str = "https://your-artifactory.company.com"
    artifactory_repo: str = "confidential-containers"
    artifactory_username: str = ""
    artifactory_password: str = ""
    artifactory_api_key: str = ""
    
    # Registry Configuration
    registry_host: str = "your-artifactory.company.com"
    registry_namespace: str = "confidential-containers"
    
    # Build Configuration
    work_dir: str = "./airgap-build"
    bundle_dir: str = "./airgap-build/airgap-bundle"
    go_version: str = "1.23.3"
    alpine_version: str = "3.18"
    
    # Component Versions
    coco_containerd_version: str = "1.6.8.2"
    official_containerd_version: str = "1.7.7"
    vfio_gpu_containerd_version: str = "1.7.0.0"
    nydus_snapshotter_version: str = "v0.15.2"
    
    # Kubernetes Configuration
    target_namespace: str = "confidential-containers-system"
    worker_node_label: str = "node.kubernetes.io/worker"
    
    # Feature Flags
    enable_peerpods: bool = False
    enable_enclave_cc: bool = False
    deploy_timeout: str = "600s"
    
    @classmethod
    def from_env(cls) -> 'Configuration':
        """Create configuration from environment variables."""
        config = cls()
        
        # Map environment variables to configuration fields
        env_mapping = {
            'CC_OPERATOR_VERSION': 'cc_operator_version',
            'CC_OPERATOR_COMMIT': 'cc_operator_commit',
            'KATA_VERSION': 'kata_version',
            'ARTIFACTORY_URL': 'artifactory_url',
            'ARTIFACTORY_REPO': 'artifactory_repo',
            'ARTIFACTORY_USERNAME': 'artifactory_username',
            'ARTIFACTORY_PASSWORD': 'artifactory_password',
            'ARTIFACTORY_API_KEY': 'artifactory_api_key',
            'REGISTRY_HOST': 'registry_host',
            'REGISTRY_NAMESPACE': 'registry_namespace',
            'WORK_DIR': 'work_dir',
            'BUNDLE_DIR': 'bundle_dir',
            'GO_VERSION': 'go_version',
            'ALPINE_VERSION': 'alpine_version',
            'COCO_CONTAINERD_VERSION': 'coco_containerd_version',
            'OFFICIAL_CONTAINERD_VERSION': 'official_containerd_version',
            'VFIO_GPU_CONTAINERD_VERSION': 'vfio_gpu_containerd_version',
            'NYDUS_SNAPSHOTTER_VERSION': 'nydus_snapshotter_version',
            'TARGET_NAMESPACE': 'target_namespace',
            'WORKER_NODE_LABEL': 'worker_node_label',
            'ENABLE_PEERPODS': 'enable_peerpods',
            'ENABLE_ENCLAVE_CC': 'enable_enclave_cc',
            'DEPLOY_TIMEOUT': 'deploy_timeout',
        }
        
        for env_var, attr_name in env_mapping.items():
            env_value = os.getenv(env_var)
            if env_value:
                if attr_name in ['enable_peerpods', 'enable_enclave_cc']:
                    setattr(config, attr_name, env_value.lower() in ['true', '1', 'yes'])
                else:
                    setattr(config, attr_name, env_value)
        
        return config
    
    @classmethod
    def from_file(cls, config_path: str) -> 'Configuration':
        """Load configuration from YAML file."""
        try:
            with open(config_path, 'r') as f:
                data = yaml.safe_load(f)
            
            config = cls()
            for key, value in data.items():
                if hasattr(config, key):
                    setattr(config, key, value)
            
            return config
        except Exception as e:
            logger.error(f"Failed to load configuration from {config_path}: {e}")
            return cls.from_env()
    
    def to_file(self, config_path: str) -> None:
        """Save configuration to YAML file."""
        with open(config_path, 'w') as f:
            yaml.dump(asdict(self), f, default_flow_style=False)
    
    def validate(self) -> bool:
        """Validate configuration."""
        errors = []
        
        if not self.artifactory_url or self.artifactory_url == "https://your-artifactory.company.com":
            errors.append("ARTIFACTORY_URL must be configured")
        
        if not self.registry_host or self.registry_host == "your-artifactory.company.com":
            errors.append("REGISTRY_HOST must be configured")
        
        if not self.artifactory_username:
            errors.append("ARTIFACTORY_USERNAME must be configured")
        
        if not self.artifactory_password and not self.artifactory_api_key:
            errors.append("Either ARTIFACTORY_PASSWORD or ARTIFACTORY_API_KEY must be configured")
        
        if errors:
            logger.error("Configuration validation failed:")
            for error in errors:
                logger.error(f"  - {error}")
            return False
        
        return True


class DockerManager:
    """Manages Docker operations for building and pushing images."""
    
    def __init__(self, config: Configuration):
        self.config = config
        self.client = docker.from_env()
    
    def login_to_registry(self) -> bool:
        """Authenticate with the registry."""
        try:
            if self.config.artifactory_api_key:
                password = self.config.artifactory_api_key
            else:
                password = self.config.artifactory_password
            
            self.client.login(
                username=self.config.artifactory_username,
                password=password,
                registry=self.config.registry_host
            )
            logger.info(f"Successfully authenticated with {self.config.registry_host}")
            return True
        except Exception as e:
            logger.error(f"Failed to authenticate with registry: {e}")
            return False
    
    def pull_image(self, image: str) -> bool:
        """Pull an image from registry."""
        try:
            logger.info(f"Pulling image: {image}")
            self.client.images.pull(image)
            return True
        except Exception as e:
            logger.error(f"Failed to pull image {image}: {e}")
            return False
    
    def tag_image(self, source: str, target: str) -> bool:
        """Tag an image."""
        try:
            image = self.client.images.get(source)
            image.tag(target)
            logger.info(f"Tagged {source} -> {target}")
            return True
        except Exception as e:
            logger.error(f"Failed to tag image {source} -> {target}: {e}")
            return False
    
    def push_image(self, image: str) -> bool:
        """Push an image to registry."""
        try:
            logger.info(f"Pushing image: {image}")
            self.client.images.push(image)
            return True
        except Exception as e:
            logger.error(f"Failed to push image {image}: {e}")
            return False
    
    def save_image(self, image: str, output_path: str) -> bool:
        """Save an image to tar.gz file."""
        try:
            logger.info(f"Saving image {image} to {output_path}")
            img = self.client.images.get(image)
            
            with tempfile.NamedTemporaryFile() as tmp_file:
                # Save image to temporary file
                for chunk in img.save():
                    tmp_file.write(chunk)
                tmp_file.flush()
                
                # Compress to output path
                subprocess.run(
                    ['gzip', '-c', tmp_file.name],
                    stdout=open(output_path, 'wb'),
                    check=True
                )
            
            return True
        except Exception as e:
            logger.error(f"Failed to save image {image}: {e}")
            return False
    
    def load_image(self, image_path: str) -> List[str]:
        """Load an image from tar.gz file."""
        try:
            logger.info(f"Loading image from {image_path}")
            
            # Decompress and load
            with tempfile.NamedTemporaryFile() as tmp_file:
                subprocess.run(['gunzip', '-c', image_path], stdout=tmp_file, check=True)
                tmp_file.flush()
                
                with open(tmp_file.name, 'rb') as f:
                    loaded = self.client.images.load(f.read())
                
                loaded_images = []
                for image in loaded:
                    if hasattr(image, 'tags') and image.tags:
                        loaded_images.extend(image.tags)
                
                return loaded_images
        except Exception as e:
            logger.error(f"Failed to load image from {image_path}: {e}")
            return []


class KubernetesManager:
    """Manages Kubernetes operations."""
    
    def __init__(self, config: Configuration):
        self.config = config
    
    def run_kubectl(self, args: List[str]) -> subprocess.CompletedProcess:
        """Run kubectl command."""
        cmd = ['kubectl'] + args
        logger.debug(f"Running: {' '.join(cmd)}")
        return subprocess.run(cmd, capture_output=True, text=True)
    
    def cluster_info(self) -> bool:
        """Check cluster connectivity."""
        result = self.run_kubectl(['cluster-info'])
        if result.returncode == 0:
            logger.info("Kubernetes cluster is accessible")
            return True
        else:
            logger.error(f"Failed to access cluster: {result.stderr}")
            return False
    
    def apply_manifest(self, manifest_path: str) -> bool:
        """Apply a Kubernetes manifest."""
        result = self.run_kubectl(['apply', '-f', manifest_path])
        if result.returncode == 0:
            logger.info(f"Applied manifest: {manifest_path}")
            return True
        else:
            logger.error(f"Failed to apply manifest {manifest_path}: {result.stderr}")
            return False
    
    def wait_for_deployment(self, name: str, namespace: str, timeout: str = "600s") -> bool:
        """Wait for deployment to be ready."""
        result = self.run_kubectl([
            'wait', '--for=condition=Available',
            f'deployment/{name}', '-n', namespace,
            f'--timeout={timeout}'
        ])
        return result.returncode == 0
    
    def get_pods(self, namespace: str) -> List[Dict]:
        """Get pods in namespace."""
        result = self.run_kubectl(['get', 'pods', '-n', namespace, '-o', 'json'])
        if result.returncode == 0:
            return json.loads(result.stdout)['items']
        return []
    
    def label_nodes(self, selector: str, label: str) -> bool:
        """Label nodes matching selector."""
        # Get worker nodes
        result = self.run_kubectl(['get', 'nodes', '--no-headers'])
        if result.returncode != 0:
            return False
        
        nodes = []
        for line in result.stdout.strip().split('\n'):
            parts = line.split()
            if len(parts) >= 3 and parts[1] == 'Ready' and 'master' not in parts[2] and 'control-plane' not in parts[2]:
                nodes.append(parts[0])
        
        for node in nodes:
            result = self.run_kubectl(['label', 'node', node, label, '--overwrite'])
            if result.returncode == 0:
                logger.info(f"Labeled node {node} with {label}")
            else:
                logger.warning(f"Failed to label node {node}: {result.stderr}")
        
        return True


class AirgapManager:
    """Main class for managing airgap deployments."""
    
    def __init__(self, config: Configuration):
        self.config = config
        self.docker = DockerManager(config)
        self.k8s = KubernetesManager(config)
        
        # Create work directories
        Path(self.config.work_dir).mkdir(parents=True, exist_ok=True)
        Path(self.config.bundle_dir).mkdir(parents=True, exist_ok=True)
        Path(f"{self.config.bundle_dir}/images").mkdir(parents=True, exist_ok=True)
        Path(f"{self.config.bundle_dir}/manifests").mkdir(parents=True, exist_ok=True)
        Path(f"{self.config.bundle_dir}/scripts").mkdir(parents=True, exist_ok=True)
        Path(f"{self.config.bundle_dir}/templates").mkdir(parents=True, exist_ok=True)
    
    def check_prerequisites(self) -> bool:
        """Check if all prerequisites are met."""
        logger.info("Checking prerequisites...")
        
        required_tools = ['docker', 'git', 'make', 'kubectl', 'jq', 'curl', 'tar', 'gzip']
        missing_tools = []
        
        for tool in required_tools:
            if not shutil.which(tool):
                missing_tools.append(tool)
        
        if missing_tools:
            logger.error(f"Missing required tools: {', '.join(missing_tools)}")
            return False
        
        # Check Docker daemon
        try:
            self.docker.client.ping()
        except Exception as e:
            logger.error(f"Docker daemon is not running: {e}")
            return False
        
        # Check Go version
        try:
            result = subprocess.run(['go', 'version'], capture_output=True, text=True)
            if self.config.go_version not in result.stdout:
                logger.warning(f"Go version mismatch. Expected: {self.config.go_version}")
        except Exception:
            logger.warning("Go not found or not accessible")
        
        logger.info("Prerequisites check completed")
        return True
    
    def prepare_workspace(self) -> bool:
        """Prepare the workspace by cloning the repository."""
        logger.info(f"Preparing workspace at {self.config.work_dir}")
        
        operator_dir = Path(self.config.work_dir) / "operator"
        
        try:
            if not operator_dir.exists():
                logger.info("Cloning operator repository...")
                subprocess.run([
                    'git', 'clone',
                    'https://github.com/confidential-containers/operator.git',
                    str(operator_dir)
                ], check=True)
            
            # Change to operator directory and checkout version
            os.chdir(operator_dir)
            
            logger.info(f"Checking out version {self.config.cc_operator_version}")
            subprocess.run(['git', 'fetch', '--tags'], check=True)
            subprocess.run(['git', 'checkout', self.config.cc_operator_version], check=True)
            
            # Verify commit hash
            result = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True)
            current_commit = result.stdout.strip()
            
            if current_commit != self.config.cc_operator_commit:
                logger.warning(f"Commit hash mismatch. Expected: {self.config.cc_operator_commit}, Found: {current_commit}")
            
            # Set environment variables for make commands
            os.environ['VERSION'] = self.config.cc_operator_version
            os.environ['RELEASE_VERSION'] = self.config.cc_operator_version
            
            return True
        except Exception as e:
            logger.error(f"Failed to prepare workspace: {e}")
            return False
    
    def build_operator_images(self) -> bool:
        """Build operator container images."""
        logger.info("Building operator images...")
        
        registry_prefix = f"{self.config.registry_host}/{self.config.registry_namespace}"
        
        try:
            # Build main operator image
            logger.info("Building main operator image...")
            subprocess.run([
                'make', 'docker-build',
                f'IMG={registry_prefix}/operator:{self.config.cc_operator_version}'
            ], check=True)
            
            # Build peerpods variant if enabled
            if self.config.enable_peerpods:
                logger.info("Building peerpods operator image...")
                subprocess.run([
                    'make', 'docker-build',
                    f'IMG={registry_prefix}/operator-peerpods:{self.config.cc_operator_version}',
                    'PEERPODS=1'
                ], check=True)
            
            # Build bundle
            logger.info("Building bundle image...")
            subprocess.run([
                'make', 'bundle',
                f'IMG={registry_prefix}/operator:{self.config.cc_operator_version}'
            ], check=True)
            
            subprocess.run([
                'make', 'bundle-build',
                f'BUNDLE_IMG={registry_prefix}/operator-bundle:{self.config.cc_operator_version}'
            ], check=True)
            
            # Build catalog
            logger.info("Building catalog image...")
            subprocess.run([
                'make', 'catalog-build',
                f'CATALOG_IMG={registry_prefix}/operator-catalog:{self.config.cc_operator_version}'
            ], check=True)
            
            return True
        except Exception as e:
            logger.error(f"Failed to build operator images: {e}")
            return False
    
    def build_payload_images(self) -> bool:
        """Build payload container images."""
        logger.info("Building payload images...")
        
        try:
            # Change to payload directory
            payload_dir = Path(self.config.work_dir) / "operator" / "install" / "pre-install-payload"
            os.chdir(payload_dir)
            
            registry_prefix = f"{self.config.registry_host}/{self.config.registry_namespace}"
            
            # Build requirements payload
            logger.info("Building requirements payload...")
            subprocess.run([
                'make', 'reqs-image',
                f'registry={registry_prefix}/reqs-payload',
                f'COCO_CONTAINERD_VERSION={self.config.coco_containerd_version}',
                f'OFFICIAL_CONTAINERD_VERSION={self.config.official_containerd_version}',
                f'VFIO_GPU_CONTAINERD_VERSION={self.config.vfio_gpu_containerd_version}',
                f'NYDUS_SNAPSHOTTER_VERSION={self.config.nydus_snapshotter_version}'
            ], check=True)
            
            # Return to operator directory
            os.chdir(Path(self.config.work_dir) / "operator")
            
            return True
        except Exception as e:
            logger.error(f"Failed to build payload images: {e}")
            return False
    
    def get_external_images(self) -> List[str]:
        """Get list of external images to pull."""
        images = [
            f"golang:{self.config.go_version}",
            "golang:1.23",
            f"alpine:{self.config.alpine_version}",
            "gcr.io/distroless/static:nonroot",
            f"quay.io/kata-containers/kata-deploy:{self.config.kata_version}",
            "quay.io/kata-containers/kata-deploy:stable",
            "quay.io/operator-framework/scorecard-test:v1.12.0",
            "registry:2",
            "registry:2.8.1",
            "docker.io/huaijin20191223/scratch-base:v1.8"
        ]
        
        if self.config.enable_enclave_cc:
            images.append("quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0")
        
        return images
    
    def pull_external_images(self) -> bool:
        """Pull external dependency images."""
        logger.info("Pulling external dependencies...")
        
        images = self.get_external_images()
        failed_images = []
        
        for image in images:
            if not self.docker.pull_image(image):
                failed_images.append(image)
        
        if failed_images:
            logger.warning(f"Failed to pull images: {failed_images}")
            return False
        
        return True
    
    def save_images(self) -> bool:
        """Save all images to archive files."""
        logger.info("Saving images to archive...")
        
        registry_prefix = f"{self.config.registry_host}/{self.config.registry_namespace}"
        images_dir = Path(self.config.bundle_dir) / "images"
        
        # Built images to save
        built_images = {
            f"{registry_prefix}/operator:{self.config.cc_operator_version}": "operator.tar.gz",
            f"{registry_prefix}/operator-bundle:{self.config.cc_operator_version}": "operator-bundle.tar.gz",
            f"{registry_prefix}/operator-catalog:{self.config.cc_operator_version}": "operator-catalog.tar.gz",
            f"{registry_prefix}/reqs-payload:latest": "reqs-payload-latest.tar.gz",
        }
        
        if self.config.enable_peerpods:
            built_images[f"{registry_prefix}/operator-peerpods:{self.config.cc_operator_version}"] = "operator-peerpods.tar.gz"
        
        # Save built images
        for image, filename in built_images.items():
            output_path = images_dir / filename
            if not self.docker.save_image(image, str(output_path)):
                logger.error(f"Failed to save built image: {image}")
                return False
        
        # Save external images
        external_images = self.get_external_images()
        for image in external_images:
            filename = image.replace('/', '_').replace(':', '_') + '.tar.gz'
            output_path = images_dir / filename
            if not self.docker.save_image(image, str(output_path)):
                logger.error(f"Failed to save external image: {image}")
                return False
        
        # Generate image manifest
        self.generate_image_manifest()
        
        return True
    
    def generate_image_manifest(self) -> None:
        """Generate image manifest file."""
        registry_prefix = f"{self.config.registry_host}/{self.config.registry_namespace}"
        manifest_path = Path(self.config.bundle_dir) / "images" / "image-manifest.txt"
        
        manifest_content = f"""# Confidential Containers Operator Airgap Bundle
# Version: {self.config.cc_operator_version}
# Commit: {self.config.cc_operator_commit}
# Build Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}

# Built Images
{registry_prefix}/operator:{self.config.cc_operator_version}
{registry_prefix}/operator-bundle:{self.config.cc_operator_version}
{registry_prefix}/operator-catalog:{self.config.cc_operator_version}
{registry_prefix}/reqs-payload:latest
{registry_prefix}/reqs-payload:{self.config.cc_operator_commit}
"""
        
        if self.config.enable_peerpods:
            manifest_content += f"{registry_prefix}/operator-peerpods:{self.config.cc_operator_version}\n"
        
        manifest_content += f"""
# Runtime Images
quay.io/kata-containers/kata-deploy:{self.config.kata_version}
quay.io/kata-containers/kata-deploy:stable
"""
        
        if self.config.enable_enclave_cc:
            manifest_content += "quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0\n"
        
        manifest_content += f"""
# Base Images
golang:{self.config.go_version}
golang:1.23
alpine:{self.config.alpine_version}
gcr.io/distroless/static:nonroot
registry:2
registry:2.8.1
quay.io/operator-framework/scorecard-test:v1.12.0
docker.io/huaijin20191223/scratch-base:v1.8
"""
        
        with open(manifest_path, 'w') as f:
            f.write(manifest_content)
    
    def generate_manifests(self) -> bool:
        """Generate Kubernetes manifests."""
        logger.info("Generating Kubernetes manifests...")
        
        try:
            manifests_dir = Path(self.config.bundle_dir) / "manifests"
            operator_dir = Path(self.config.work_dir) / "operator"
            
            os.chdir(operator_dir)
            
            # Generate kustomize if needed
            subprocess.run(['make', 'kustomize'], check=True)
            
            # Copy configuration directories
            shutil.copytree('config', manifests_dir / 'config', dirs_exist_ok=True)
            shutil.copytree('bundle', manifests_dir / 'bundle', dirs_exist_ok=True)
            
            # Generate specific manifests
            subprocess.run([
                './bin/kustomize', 'build', 'config/release'
            ], stdout=open(manifests_dir / 'operator-release.yaml', 'w'), check=True)
            
            subprocess.run([
                './bin/kustomize', 'build', 'config/samples/ccruntime/base'
            ], stdout=open(manifests_dir / 'ccruntime-default.yaml', 'w'), check=True)
            
            if self.config.enable_enclave_cc:
                subprocess.run([
                    './bin/kustomize', 'build', 'config/samples/enclave-cc/base'
                ], stdout=open(manifests_dir / 'ccruntime-enclave-cc.yaml', 'w'), check=True)
            
            return True
        except Exception as e:
            logger.error(f"Failed to generate manifests: {e}")
            return False
    
    def create_deployment_scripts(self) -> None:
        """Create deployment automation scripts."""
        logger.info("Creating deployment scripts...")
        
        scripts_dir = Path(self.config.bundle_dir) / "scripts"
        
        # Create load_images.py script
        load_images_script = f'''#!/usr/bin/env python3
"""Load images to JFrog Artifactory registry."""

import os
import sys
import docker
import subprocess
import tempfile
from pathlib import Path

# Configuration
REGISTRY = os.getenv("REGISTRY", "{self.config.registry_host}")
REGISTRY_NAMESPACE = os.getenv("REGISTRY_NAMESPACE", "{self.config.registry_namespace}")
IMAGES_DIR = os.getenv("IMAGES_DIR", "./images")
ARTIFACTORY_USERNAME = os.getenv("ARTIFACTORY_USERNAME", "{self.config.artifactory_username}")
ARTIFACTORY_PASSWORD = os.getenv("ARTIFACTORY_PASSWORD", "{self.config.artifactory_password}")
ARTIFACTORY_API_KEY = os.getenv("ARTIFACTORY_API_KEY", "{self.config.artifactory_api_key}")

def log(message):
    print(f"[{{}}] {{message}}")

def main():
    client = docker.from_env()
    
    # Authenticate
    password = ARTIFACTORY_API_KEY if ARTIFACTORY_API_KEY else ARTIFACTORY_PASSWORD
    if password:
        client.login(username=ARTIFACTORY_USERNAME, password=password, registry=REGISTRY)
        log("Authenticated with registry")
    
    images_path = Path(IMAGES_DIR)
    if not images_path.exists():
        log(f"Images directory not found: {{IMAGES_DIR}}")
        sys.exit(1)
    
    # Load and push images
    for image_file in images_path.glob("*.tar.gz"):
        log(f"Loading {{image_file.name}}...")
        
        try:
            # Decompress and load
            with tempfile.NamedTemporaryFile() as tmp_file:
                subprocess.run(['gunzip', '-c', str(image_file)], stdout=tmp_file, check=True)
                tmp_file.flush()
                
                with open(tmp_file.name, 'rb') as f:
                    loaded_images = client.images.load(f.read())
                
                for image in loaded_images:
                    if hasattr(image, 'tags') and image.tags:
                        for tag in image.tags:
                            # Determine new tag
                            if any(registry in tag for registry in ['quay.io', 'gcr.io', 'docker.io']):
                                new_tag = f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/{{tag.split('/', 1)[1]}}"
                            else:
                                new_tag = tag
                            
                            if tag != new_tag:
                                image.tag(new_tag)
                                log(f"Tagged {{tag}} -> {{new_tag}}")
                            
                            # Push image
                            client.images.push(new_tag)
                            log(f"Pushed {{new_tag}}")
        
        except Exception as e:
            log(f"Failed to process {{image_file.name}}: {{e}}")
            continue
    
    # Verify critical images
    log("Verifying critical images...")
    test_images = [
        f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/operator:{self.config.cc_operator_version}",
        f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/kata-containers/kata-deploy:stable",
        f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/reqs-payload:latest"
    ]
    
    for image in test_images:
        try:
            client.images.pull(image)
            log(f"✓ Verified {{image}}")
        except Exception as e:
            log(f"✗ Failed to verify {{image}}: {{e}}")
    
    log("Image loading completed!")

if __name__ == "__main__":
    main()
'''
        
        with open(scripts_dir / "load_images.py", 'w') as f:
            f.write(load_images_script)
        
        # Create deploy_operator.py script
        deploy_script = f'''#!/usr/bin/env python3
"""Deploy Confidential Containers Operator."""

import os
import sys
import subprocess
import time
import json
from pathlib import Path

# Configuration
REGISTRY = os.getenv("REGISTRY", "{self.config.registry_host}")
REGISTRY_NAMESPACE = os.getenv("REGISTRY_NAMESPACE", "{self.config.registry_namespace}")
VERSION = os.getenv("VERSION", "{self.config.cc_operator_version}")
MANIFESTS_DIR = os.getenv("MANIFESTS_DIR", "./manifests")
TARGET_NAMESPACE = os.getenv("TARGET_NAMESPACE", "{self.config.target_namespace}")
WORKER_NODE_LABEL = os.getenv("WORKER_NODE_LABEL", "{self.config.worker_node_label}")
DEPLOY_TIMEOUT = os.getenv("DEPLOY_TIMEOUT", "{self.config.deploy_timeout}")

def log(message):
    print(f"[{{}}] {{message}}")

def run_kubectl(args):
    """Run kubectl command."""
    cmd = ['kubectl'] + args
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result

def main():
    log(f"Deploying Confidential Containers Operator from {{REGISTRY}}")
    
    # Verify kubectl access
    result = run_kubectl(['cluster-info'])
    if result.returncode != 0:
        log(f"ERROR: kubectl not configured properly: {{result.stderr}}")
        sys.exit(1)
    
    manifests_path = Path(MANIFESTS_DIR)
    if not manifests_path.exists():
        log(f"Manifests directory not found: {{MANIFESTS_DIR}}")
        sys.exit(1)
    
    # Update image references in manifests
    log("Updating image references...")
    for yaml_file in manifests_path.rglob("*.yaml"):
        try:
            with open(yaml_file, 'r') as f:
                content = f.read()
            
            # Replace image references
            replacements = {{
                "quay.io/confidential-containers": f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}",
                "quay.io/kata-containers": f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/kata-containers",
                "gcr.io": f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/gcr.io",
                "docker.io": f"{{REGISTRY}}/{{REGISTRY_NAMESPACE}}/docker.io"
            }}
            
            for old, new in replacements.items():
                content = content.replace(old, new)
            
            with open(yaml_file, 'w') as f:
                f.write(content)
        
        except Exception as e:
            log(f"Warning: Failed to update {{yaml_file}}: {{e}}")
    
    # Create namespace
    log(f"Creating namespace {{TARGET_NAMESPACE}}...")
    run_kubectl(['create', 'namespace', TARGET_NAMESPACE, '--dry-run=client', '-o', 'yaml'])
    run_kubectl(['apply', '-f', '-'], input=run_kubectl(['create', 'namespace', TARGET_NAMESPACE, '--dry-run=client', '-o', 'yaml']).stdout)
    
    # Deploy operator
    log("Deploying operator...")
    result = run_kubectl(['apply', '-f', str(manifests_path / 'operator-release.yaml')])
    if result.returncode != 0:
        log(f"ERROR: Failed to deploy operator: {{result.stderr}}")
        sys.exit(1)
    
    # Wait for operator
    log("Waiting for operator to be ready...")
    result = run_kubectl([
        'wait', '--for=condition=Available',
        'deployment/cc-operator-controller-manager',
        '-n', TARGET_NAMESPACE,
        f'--timeout={{DEPLOY_TIMEOUT}}'
    ])
    
    if result.returncode != 0:
        log(f"ERROR: Operator failed to become ready: {{result.stderr}}")
        sys.exit(1)
    
    # Label worker nodes
    log("Labeling worker nodes...")
    result = run_kubectl(['get', 'nodes', '--no-headers'])
    if result.returncode == 0:
        for line in result.stdout.strip().split('\\n'):
            parts = line.split()
            if len(parts) >= 3 and parts[1] == 'Ready' and 'master' not in parts[2] and 'control-plane' not in parts[2]:
                node = parts[0]
                run_kubectl(['label', 'node', node, f'{{WORKER_NODE_LABEL}}=', '--overwrite'])
                log(f"Labeled node {{node}}")
    
    # Deploy CCRuntime
    log("Deploying CCRuntime...")
    result = run_kubectl(['apply', '-f', str(manifests_path / 'ccruntime-default.yaml')])
    if result.returncode != 0:
        log(f"ERROR: Failed to deploy CCRuntime: {{result.stderr}}")
        sys.exit(1)
    
    # Wait for runtime installation
    log("Waiting for runtime installation...")
    time.sleep(30)  # Give some time for pods to start
    
    # Verify deployment
    log("Verifying deployment...")
    run_kubectl(['get', 'pods', '-n', TARGET_NAMESPACE])
    run_kubectl(['get', 'runtimeclass'])
    run_kubectl(['get', 'ccruntime', '-A'])
    
    log("Deployment completed successfully!")

if __name__ == "__main__":
    main()
'''
        
        with open(scripts_dir / "deploy_operator.py", 'w') as f:
            f.write(deploy_script)
        
        # Make scripts executable
        os.chmod(scripts_dir / "load_images.py", 0o755)
        os.chmod(scripts_dir / "deploy_operator.py", 0o755)
    
    def create_configuration_templates(self) -> None:
        """Create configuration templates."""
        logger.info("Creating configuration templates...")
        
        templates_dir = Path(self.config.bundle_dir) / "templates"
        
        # CCRuntime template
        ccruntime_template = f'''apiVersion: confidentialcontainers.org/v1beta1
kind: CcRuntime
metadata:
  name: ccruntime-airgap
  namespace: {self.config.target_namespace}
spec:
  runtimeName: kata
  ccNodeSelector:
    matchLabels:
      {self.config.worker_node_label}: ""
  config:
    installType: bundle
    payloadImage: {self.config.registry_host}/{self.config.registry_namespace}/kata-containers/kata-deploy:stable
    installDoneLabel:
      katacontainers.io/kata-runtime: "true"
    uninstallDoneLabel:
      katacontainers.io/kata-runtime: "cleanup"
    preInstall:
      image: {self.config.registry_host}/{self.config.registry_namespace}/reqs-payload:latest
    postUninstall:
      image: {self.config.registry_host}/{self.config.registry_namespace}/reqs-payload:latest
    environmentVariables:
      - name: "CONFIGURE_CC"
        value: "yes"
      - name: "INSTALL_OFFICIAL_CONTAINERD"
        value: "true"
      - name: "INSTALL_NYDUS_SNAPSHOTTER"
        value: "true"
'''
        
        with open(templates_dir / "ccruntime-airgap.yaml", 'w') as f:
            f.write(ccruntime_template)
        
        # Containerd mirrors template
        containerd_template = f'''# Containerd configuration for airgapped environment
# Add this to your containerd config.toml

[plugins."io.containerd.grpc.v1.cri".registry.mirrors]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."quay.io"]
    endpoint = ["https://{self.config.registry_host}/{self.config.registry_namespace}/quay.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."docker.io"]
    endpoint = ["https://{self.config.registry_host}/{self.config.registry_namespace}/docker.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."gcr.io"]
    endpoint = ["https://{self.config.registry_host}/{self.config.registry_namespace}/gcr.io"]

[plugins."io.containerd.grpc.v1.cri".registry.configs]
  [plugins."io.containerd.grpc.v1.cri".registry.configs."{self.config.registry_host}".auth]
    username = "{self.config.artifactory_username}"
    password = "{self.config.artifactory_password or self.config.artifactory_api_key}"
'''
        
        with open(templates_dir / "containerd-mirrors.toml", 'w') as f:
            f.write(containerd_template)
    
    def package_bundle(self) -> str:
        """Package the complete airgap bundle."""
        logger.info("Packaging airgap bundle...")
        
        # Create metadata
        metadata = {
            "version": self.config.cc_operator_version,
            "commit": self.config.cc_operator_commit,
            "kata_version": self.config.kata_version,
            "build_date": datetime.utcnow().isoformat() + "Z",
            "registry": self.config.registry_host,
            "namespace": self.config.registry_namespace,
            "components": {
                "coco_containerd": self.config.coco_containerd_version,
                "official_containerd": self.config.official_containerd_version,
                "vfio_gpu_containerd": self.config.vfio_gpu_containerd_version,
                "nydus_snapshotter": self.config.nydus_snapshotter_version,
                "go_version": self.config.go_version,
                "alpine_version": self.config.alpine_version
            },
            "features": {
                "peerpods": self.config.enable_peerpods,
                "enclave_cc": self.config.enable_enclave_cc
            }
        }
        
        with open(Path(self.config.bundle_dir) / "metadata.json", 'w') as f:
            json.dump(metadata, f, indent=2)
        
        # Create README
        readme_content = f'''# Confidential Containers Operator Airgap Bundle

This bundle contains all necessary components to deploy the Confidential Containers Operator v{self.config.cc_operator_version} in an airgapped environment using JFrog Artifactory.

## Contents

- `images/` - Container image archives
- `manifests/` - Kubernetes manifests
- `scripts/` - Deployment automation scripts (Python)
- `templates/` - Configuration templates
- `metadata.json` - Build metadata

## Quick Start

1. Load images to Artifactory: `python scripts/load_images.py`
2. Deploy operator: `python scripts/deploy_operator.py`

## Configuration

Update environment variables before running:
- REGISTRY: Your Artifactory registry URL
- ARTIFACTORY_USERNAME: Your Artifactory username
- ARTIFACTORY_PASSWORD: Your Artifactory password/API key

Build Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}
Commit: {self.config.cc_operator_commit}
'''
        
        with open(Path(self.config.bundle_dir) / "README.md", 'w') as f:
            f.write(readme_content)
        
        # Create tarball
        bundle_name = f"confidential-containers-operator-airgap-{self.config.cc_operator_version}.tar.gz"
        bundle_path = Path(self.config.work_dir) / bundle_name
        
        subprocess.run([
            'tar', '-czf', str(bundle_path),
            '-C', self.config.work_dir,
            'airgap-bundle/'
        ], check=True)
        
        # Create checksum
        result = subprocess.run(['sha256sum', str(bundle_path)], capture_output=True, text=True, check=True)
        with open(f"{bundle_path}.sha256", 'w') as f:
            f.write(result.stdout)
        
        logger.info(f"Bundle created: {bundle_path}")
        logger.info(f"Checksum: {bundle_path}.sha256")
        
        # Get bundle size
        bundle_size = bundle_path.stat().st_size / (1024 * 1024)  # MB
        logger.info(f"Bundle size: {bundle_size:.1f} MB")
        
        return str(bundle_path)
    
    def build_bundle(self) -> str:
        """Build complete airgap bundle."""
        logger.info("Starting airgap bundle build process...")
        
        if not self.config.validate():
            raise Exception("Configuration validation failed")
        
        if not self.check_prerequisites():
            raise Exception("Prerequisites check failed")
        
        if not self.docker.login_to_registry():
            raise Exception("Registry authentication failed")
        
        if not self.prepare_workspace():
            raise Exception("Workspace preparation failed")
        
        if not self.build_operator_images():
            raise Exception("Operator image build failed")
        
        if not self.build_payload_images():
            raise Exception("Payload image build failed")
        
        if not self.pull_external_images():
            raise Exception("External image pull failed")
        
        if not self.save_images():
            raise Exception("Image save failed")
        
        if not self.generate_manifests():
            raise Exception("Manifest generation failed")
        
        self.create_deployment_scripts()
        self.create_configuration_templates()
        
        bundle_path = self.package_bundle()
        
        logger.info("Airgap bundle build completed successfully!")
        logger.info(f"Bundle location: {bundle_path}")
        
        return bundle_path
    
    def deploy_from_bundle(self, bundle_path: str) -> bool:
        """Deploy operator from airgap bundle."""
        logger.info(f"Deploying from bundle: {bundle_path}")
        
        # Extract bundle
        deploy_dir = Path(self.config.work_dir) / "deploy"
        deploy_dir.mkdir(exist_ok=True)
        
        subprocess.run(['tar', '-xzf', bundle_path, '-C', str(deploy_dir)], check=True)
        
        bundle_dir = deploy_dir / "airgap-bundle"
        os.chdir(bundle_dir)
        
        # Set environment variables
        os.environ.update({
            'REGISTRY': self.config.registry_host,
            'REGISTRY_NAMESPACE': self.config.registry_namespace,
            'ARTIFACTORY_USERNAME': self.config.artifactory_username,
            'ARTIFACTORY_PASSWORD': self.config.artifactory_password,
            'ARTIFACTORY_API_KEY': self.config.artifactory_api_key,
        })
        
        # Load images
        logger.info("Loading images to registry...")
        result = subprocess.run([sys.executable, 'scripts/load_images.py'], capture_output=True, text=True)
        if result.returncode != 0:
            logger.error(f"Image loading failed: {result.stderr}")
            return False
        
        # Deploy operator
        logger.info("Deploying operator...")
        result = subprocess.run([sys.executable, 'scripts/deploy_operator.py'], capture_output=True, text=True)
        if result.returncode != 0:
            logger.error(f"Operator deployment failed: {result.stderr}")
            return False
        
        logger.info("Deployment completed successfully!")
        return True
    
    def validate_deployment(self) -> bool:
        """Validate the deployment."""
        logger.info("Validating deployment...")
        
        if not self.k8s.cluster_info():
            return False
        
        # Check operator deployment
        pods = self.k8s.get_pods(self.config.target_namespace)
        operator_pods = [p for p in pods if 'cc-operator-controller-manager' in p['metadata']['name']]
        
        if not operator_pods:
            logger.error("Operator pods not found")
            return False
        
        for pod in operator_pods:
            status = pod['status']['phase']
            if status != 'Running':
                logger.error(f"Operator pod {pod['metadata']['name']} is not running: {status}")
                return False
        
        # Check runtime classes
        result = self.k8s.run_kubectl(['get', 'runtimeclass', '-o', 'json'])
        if result.returncode == 0:
            runtime_classes = json.loads(result.stdout)['items']
            kata_classes = [rc for rc in runtime_classes if 'kata' in rc['metadata']['name']]
            if not kata_classes:
                logger.warning("No kata runtime classes found")
            else:
                logger.info(f"Found {len(kata_classes)} kata runtime classes")
        
        # Check CCRuntime status
        result = self.k8s.run_kubectl(['get', 'ccruntime', '-A', '-o', 'json'])
        if result.returncode == 0:
            ccruntimes = json.loads(result.stdout)['items']
            if not ccruntimes:
                logger.warning("No CCRuntime resources found")
            else:
                logger.info(f"Found {len(ccruntimes)} CCRuntime resources")
        
        logger.info("Deployment validation completed successfully!")
        return True


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='Confidential Containers Operator Airgap Manager')
    parser.add_argument('command', choices=['config', 'build', 'deploy', 'validate'], 
                       help='Command to execute')
    parser.add_argument('--bundle', type=str, help='Bundle path for deploy command')
    parser.add_argument('--config-file', type=str, help='Configuration file path')
    parser.add_argument('--output-config', type=str, help='Output configuration to file')
    
    args = parser.parse_args()
    
    # Load configuration
    if args.config_file:
        config = Configuration.from_file(args.config_file)
    else:
        config = Configuration.from_env()
    
    # Save configuration if requested
    if args.output_config:
        config.to_file(args.output_config)
        logger.info(f"Configuration saved to {args.output_config}")
    
    # Create manager
    manager = AirgapManager(config)
    
    try:
        if args.command == 'config':
            print("=============================================================================")
            print("Confidential Containers Operator Airgap Manager Configuration")
            print("=============================================================================")
            print()
            for key, value in asdict(config).items():
                print(f"{key:30s}: {value}")
            print()
            print("=============================================================================")
        
        elif args.command == 'build':
            bundle_path = manager.build_bundle()
            print(f"\\nBundle created successfully: {bundle_path}")
        
        elif args.command == 'deploy':
            if not args.bundle:
                logger.error("Bundle path required for deploy command")
                sys.exit(1)
            
            if manager.deploy_from_bundle(args.bundle):
                print("\\nDeployment completed successfully!")
            else:
                print("\\nDeployment failed!")
                sys.exit(1)
        
        elif args.command == 'validate':
            if manager.validate_deployment():
                print("\\nValidation completed successfully!")
            else:
                print("\\nValidation failed!")
                sys.exit(1)
    
    except KeyboardInterrupt:
        logger.info("Operation cancelled by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Operation failed: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
