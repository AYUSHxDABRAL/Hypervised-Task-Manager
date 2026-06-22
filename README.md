# 🚀 Hypervised Task Manager

A distributed task scheduling and resource management system designed for virtualized environments. The project efficiently distributes workloads across multiple Virtual Machines (VMs), monitors system resources in real time, and improves overall resource utilization through intelligent scheduling and load balancing.

---

## 📌 Features

✅ Distributed Task Execution

✅ Real-Time Resource Monitoring

✅ Dynamic Task Scheduling

✅ Intelligent Load Balancing

✅ Agent-Based Architecture

✅ Task Status Tracking

✅ Controller-Agent Communication

✅ Scalable Multi-VM Deployment

---

## 🏗️ System Architecture

### Controller (Host Machine)
The Controller acts as the central management unit.

**Responsibilities:**
- Monitor VM resource usage
- Schedule and assign tasks
- Maintain system logs
- Balance workload across VMs
- Collect execution reports

### Agent (Virtual Machine)
Each VM runs an Agent responsible for task execution.

**Responsibilities:**
- Receive tasks from Controller
- Execute assigned jobs
- Monitor CPU and Memory usage
- Send status updates
- Report execution results

---

## ⚙️ Technology Stack

| Component | Technology |
|------------|------------|
| Language | C / C++ |
| Networking | TCP Sockets |
| Virtualization | VirtualBox |
| Frontend | HTML, CSS, JavaScript |
| Platform | Linux / Windows |

---

## 📂 Project Structure

```text
Hypervised-Task-Manager/
│
├── controller/
│   ├── scheduler.cpp
│   ├── load_balancer.cpp
│   └── controller_main.cpp
│
├── agent/
│   ├── agent_main.cpp
│   ├── task_executor.cpp
│   ├── resource_monitor.cpp
│   └── preempt_handler.cpp
│
├── network/
│   ├── client.cpp
│   └── server.cpp
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
│
├── logs/
│
└── README.md
```

---

## 🔄 Workflow

```text
Task Request
      │
      ▼
 Controller
      │
      ▼
 Resource Analysis
      │
      ▼
 VM Selection
      │
      ▼
 Task Assignment
      │
      ▼
 Agent Execution
      │
      ▼
 Result Reporting
      │
      ▼
 Controller Dashboard
```

---

## 🎯 Objectives

- Optimize resource utilization in virtualized environments
- Reduce workload imbalance among VMs
- Improve task execution efficiency
- Demonstrate distributed computing concepts
- Implement real-world scheduling techniques

---

## 🌟 Applications

- Cloud Resource Management
- Distributed Computing Systems
- Virtual Machine Monitoring
- Academic Research Projects
- Operating System Simulations
- Data Center Workload Management

---

## 🔮 Future Enhancements

- Machine Learning Based Scheduling
- Docker Integration
- Kubernetes Support
- Predictive Resource Allocation
- Task Migration Between VMs
- Secure Communication Layer
- Advanced Monitoring Dashboard

---

## 📚 Concepts Implemented

- Operating Systems
- Process Scheduling
- Resource Management
- Virtualization
- Socket Programming
- Distributed Systems
- Load Balancing

---

## 👨‍💻 Author

### Ayush Dabral

Computer Science Engineering Student

---

⭐ If you found this project useful, consider giving it a star.
