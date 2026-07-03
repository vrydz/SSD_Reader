import platform
import subprocess
import json
import re
import os
from datetime import datetime

class SSDReader:
    def __init__(self):
        self.os_type = platform.system().lower()
        self.ssd_list = []
        
    def get_ssd_info(self):
        """Fungsi utama untuk mengumpulkan semua info SSD"""
        print("=" * 60)
        print("SSD SPECIFICATION READER")
        print(f"Operating System: {platform.system()} {platform.release()}")
        print(f"Python Version: {platform.python_version()}")
        print("=" * 60)
        
        if self.os_type == "windows":
            self._get_windows_ssd()
        elif self.os_type == "linux":
            self._get_linux_ssd()
        elif self.os_type == "darwin":
            self._get_macos_ssd()
            
        return self.ssd_list
    
    def _run_command(self, command, shell=False):
        """Helper untuk menjalankan command"""
        try:
            result = subprocess.run(command, shell=shell, capture_output=True, text=True)
            return result.stdout.strip() if result.returncode == 0 else ""
        except Exception as e:
            return f"Error: {str(e)}"
    
    def _get_windows_ssd(self):
        """Mendapatkan info SSD di Windows menggunakan WMI dan PowerShell"""
        try:
            # Menggunakan PowerShell untuk mendapatkan info disk fisik
            ps_cmd = "Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, Size, SerialNumber, FirmwareVersion, BusType | ConvertTo-Json"
            
            result = self._run_command(["powershell", "-Command", ps_cmd], shell=False)
            
            if result and result.startswith("["):
                disks = json.loads(result)
                if not isinstance(disks, list):
                    disks = [disks]
                    
                for disk in disks:
                    if disk.get("MediaType") == "SSD":
                        ssd_info = {
                            "Device ID": disk.get("DeviceId", "N/A"),
                            "Model": disk.get("FriendlyName", "N/A"),
                            "Serial Number": disk.get("SerialNumber", "N/A"),
                            "Firmware": disk.get("FirmwareVersion", "N/A"),
                            "Interface": disk.get("BusType", "N/A"),
                            "Capacity": self._bytes_to_gb(disk.get("Size", 0)),
                            "Type": "SSD"
                        }
                        
                        # Coba ambil SMART info tambahan
                        smart_data = self._get_smart_windows(disk.get("DeviceId"))
                        ssd_info.update(smart_data)
                        
                        self.ssd_list.append(ssd_info)
                        
            # Alternatif menggunakan WMIC jika PowerShell gagal
            if not self.ssd_list:
                self._get_windows_wmic()
                
        except Exception as e:
            print(f"Error reading Windows SSD: {e}")
    
    def _get_windows_wmic(self):
        """Fallback menggunakan WMIC"""
        try:
            cmd = "wmic diskdrive get Model,Size,MediaType,SerialNumber,InterfaceType /format:csv"
            result = self._run_command(cmd, shell=True)
            
            lines = result.split('\n')
            for line in lines[2:]:  # Skip header
                if 'SSD' in line or 'Solid' in line:
                    parts = line.split(',')
                    if len(parts) >= 5:
                        self.ssd_list.append({
                            "Model": parts[1].strip(),
                            "Serial": parts[2].strip(),
                            "Size": self._bytes_to_gb(int(parts[3].strip())),
                            "Interface": parts[4].strip(),
                            "Type": "SSD"
                        })
        except Exception as e:
            print(f"Error WMIC: {e}")
    
    def _get_smart_windows(self, device_id):
        """Mencoba membaca SMART data di Windows"""
        smart_info = {}
        try:
            # Menggunakan PowerShell untuk SMART data (perlu admin privileges)
            ps_smart = f"Get-PhysicalDisk | Where-Object DeviceId -eq {device_id} | Get-StorageReliabilityCounter | Select-Object Temperature, Wear, PowerOnHours | ConvertTo-Json"
            result = self._run_command(["powershell", "-Command", ps_smart])
            
            if result and result != "" and not result.startswith("Error"):
                try:
                    smart_data = json.loads(result)
                    if isinstance(smart_data, dict):
                        smart_info["Temperature"] = f"{smart_data.get('Temperature', 'N/A')} °C"
                        smart_info["Power On Hours"] = smart_data.get("PowerOnHours", "N/A")
                        smart_info["Wear Level"] = smart_data.get("Wear", "N/A")
                except:
                    pass
        except:
            pass
        return smart_info
    
    def _get_linux_ssd(self):
        """Mendapatkan info SSD di Linux"""
        try:
            # Cek NVMe SSD terlebih dahulu
            self._get_nvme_info()
            
            # Cek SATA SSD menggunakan smartctl
            self._get_sata_ssd_linux()
            
            # Jika smartctl tidak tersedia, gunakan /sys/class/block
            if not self.ssd_list:
                self._get_linux_block_info()
                
        except Exception as e:
            print(f"Error reading Linux SSD: {e}")
    
    def _get_nvme_info(self):
        """Mendapatkan info NVMe SSD di Linux"""
        try:
            # Cek nvme-cli
            result = self._run_command(["nvme", "list"])
            if result and "Node" in result:
                lines = result.split('\n')[2:]  # Skip header
                for line in lines:
                    if line.strip():
                        parts = line.split()
                        if len(parts) >= 4:
                            device = parts[0]
                            model = " ".join(parts[3:-3]) if len(parts) > 6 else parts[3]
                            size = parts[-3] if len(parts) > 3 else "Unknown"
                            
                            # Ambil detail NVMe
                            detail = self._run_command(["nvme", "smart-log", device])
                            
                            ssd_info = {
                                "Device": device,
                                "Model": model,
                                "Size": size,
                                "Interface": "NVMe",
                                "Type": "SSD (NVMe)"
                            }
                            
                            # Parse smart-log
                            for d_line in detail.split('\n'):
                                if "temperature" in d_line.lower():
                                    ssd_info["Temperature"] = d_line.split(':')[1].strip()
                                elif "percentage used" in d_line.lower():
                                    try:
                                        used = int(d_line.split(':')[1].strip().replace('%', ''))
                                        ssd_info["Health"] = f"{100 - used}%"
                                    except:
                                        ssd_info["Health"] = d_line.split(':')[1].strip()
                                elif "power on hours" in d_line.lower():
                                    ssd_info["Power On Hours"] = d_line.split(':')[1].strip()
                            
                            self.ssd_list.append(ssd_info)
        except FileNotFoundError:
            pass  # nvme-cli tidak terinstall
        except Exception as e:
            pass
    
    def _get_sata_ssd_linux(self):
        """Mendapatkan SATA SSD menggunakan smartctl"""
        try:
            # Scan disk
            disks = self._run_command(["smartctl", "--scan"])
            if not disks:
                return
            
            for line in disks.split('\n'):
                if '/dev/' in line:
                    device = line.split()[0]
                    
                    # Cek info disk
                    info = self._run_command(["smartctl", "-i", device])
                    
                    if "SSD" in info or "Solid State" in info:
                        ssd_data = {"Device": device, "Type": "SSD (SATA)"}
                        
                        for info_line in info.split('\n'):
                            if "Model Family" in info_line:
                                ssd_data["Family"] = info_line.split(':')[1].strip()
                            elif "Device Model" in info_line or "Product" in info_line:
                                ssd_data["Model"] = info_line.split(':')[1].strip()
                            elif "Serial Number" in info_line:
                                ssd_data["Serial Number"] = info_line.split(':')[1].strip()
                            elif "Firmware Version" in info_line:
                                ssd_data["Firmware"] = info_line.split(':')[1].strip()
                            elif "User Capacity" in info_line:
                                ssd_data["Capacity"] = info_line.split('[')[1].split(']')[0] if '[' in info_line else info_line.split(':')[1].strip()
                        
                        # Ambil SMART data
                        smart = self._run_command(["smartctl", "-A", device])
                        for smart_line in smart.split('\n'):
                            if "Temperature" in smart_line and "Celsius" in smart_line:
                                parts = smart_line.split()
                                temp = parts[-1] if parts[-1].isdigit() else "N/A"
                                ssd_data["Temperature"] = f"{temp} °C" if temp != "N/A" else "N/A"
                            elif "Wear_Leveling_Count" in smart_line or "Percent_Lifetime_Used" in smart_line:
                                ssd_data["Health"] = smart_line.split()[3] + "%" if len(smart_line.split()) > 3 else "N/A"
                            elif "Power_On_Hours" in smart_line:
                                ssd_data["Power On Hours"] = smart_line.split()[9] if len(smart_line.split()) > 9 else "N/A"
                        
                        self.ssd_list.append(ssd_data)
                        
        except FileNotFoundError:
            print("Note: smartctl tidak ditemukan. Install smartmontools untuk fitur lengkap.")
        except Exception as e:
            pass
    
    def _get_linux_block_info(self):
        """Fallback menggunakan /sys/class/block"""
        try:
            block_path = "/sys/class/block"
            for device in os.listdir(block_path):
                rotational = os.path.join(block_path, device, "queue/rotational")
                if os.path.exists(rotational):
                    with open(rotational, 'r') as f:
                        is_hdd = f.read().strip()
                        if is_hdd == "0":  # 0 berarti SSD
                            size_file = os.path.join(block_path, device, "size")
                            size_bytes = 0
                            if os.path.exists(size_file):
                                with open(size_file, 'r') as sf:
                                    size_bytes = int(sf.read().strip()) * 512  # Sector size
                            
                            self.ssd_list.append({
                                "Device": f"/dev/{device}",
                                "Model": "Unknown (requires root)",
                                "Size": self._bytes_to_gb(size_bytes),
                                "Type": "SSD (Non-rotational)"
                            })
        except Exception as e:
            pass
    
    def _get_macos_ssd(self):
        """Mendapatkan info SSD di macOS"""
        try:
            # Gunakan system_profiler
            result = self._run_command(["system_profiler", "SPNVMeDataType", "SPSerialATADataType"])
            
            # Parse output
            current_ssd = {}
            for line in result.split('\n'):
                line = line.strip()
                if "NVMe" in line or "SSD" in line:
                    if current_ssd:
                        self.ssd_list.append(current_ssd)
                    current_ssd = {"Type": "SSD", "Interface": "NVMe" if "NVMe" in line else "SATA"}
                elif ":" in line and current_ssd:
                    key, val = line.split(":", 1)
                    key = key.strip()
                    val = val.strip()
                    
                    if "Device Model" in key or "Model Number" in key:
                        current_ssd["Model"] = val
                    elif "Serial Number" in key:
                        current_ssd["Serial Number"] = val
                    elif "Size" in key or "Capacity" in key:
                        current_ssd["Capacity"] = val
                    elif "Revision" in key:
                        current_ssd["Firmware"] = val
            
            if current_ssd:
                self.ssd_list.append(current_ssd)
                
        except Exception as e:
            print(f"Error reading macOS SSD: {e}")
    
    def _bytes_to_gb(self, bytes_val):
        """Konversi bytes ke GB/TB"""
        try:
            bytes_val = int(bytes_val)
            gb = bytes_val / (1024**3)
            if gb > 1000:
                return f"{gb/1024:.2f} TB"
            return f"{gb:.2f} GB"
        except:
            return "Unknown"
    
    def display_info(self):
        """Menampilkan informasi dengan format yang rapi"""
        if not self.ssd_list:
            print("\nTidak ditemukan SSD atau akses ditolak (coba jalankan sebagai Administrator/Root)")
            print("\nTips:")
            if self.os_type == "windows":
                print("- Pastikan Anda menggunakan Windows 8/10/11 (StorageReliabilityCounter tersedia)")
                print("- Coba jalankan: wmic diskdrive get model,name,size")
            elif self.os_type == "linux":
                print("- Install: sudo apt-get install smartmontools nvme-cli")
                print("- Coba jalankan: sudo fdisk -l")
            return
        
        for idx, ssd in enumerate(self.ssd_list, 1):
            print(f"\n{'─' * 60}")
            print(f"SSD #{idx}")
            print(f"{'─' * 60}")
            
            # Urutkan kunci untuk tampilan yang konsisten
            priority_keys = ["Model", "Device", "Type", "Interface", "Capacity", "Size", 
                           "Serial Number", "Firmware", "Temperature", "Health", 
                           "Power On Hours", "Wear Level", "Family"]
            
            for key in priority_keys:
                if key in ssd and ssd[key]:
                    print(f"{key:.<30} {ssd[key]}")
            
            # Tampilkan sisa key yang belum ditampilkan
            for key, value in ssd.items():
                if key not in priority_keys and value:
                    print(f"{key:.<30} {value}")

def check_requirements():
    """Cek apakah tools yang diperlukan tersedia"""
    reqs = []
    os_type = platform.system().lower()
    
    if os_type == "linux":
        # Cek smartctl
        if subprocess.run(["which", "smartctl"], capture_output=True).returncode != 0:
            reqs.append("smartmontools (sudo apt install smartmontools)")
        # Cek nvme-cli
        if subprocess.run(["which", "nvme"], capture_output=True).returncode != 0:
            reqs.append("nvme-cli (sudo apt install nvme-cli)")
    
    if reqs:
        print("INFO: Install package berikut untuk hasil optimal:")
        for req in reqs:
            print(f"  - {req}")
        print()

if __name__ == "__main__":
    # Cek requirements
    check_requirements()
    
    # Jalankan reader
    reader = SSDReader()
    reader.get_ssd_info()
    reader.display_info()
    
    print(f"\n{'=' * 60}")
    print("Catatan:")
    if platform.system().lower() == "windows":
        print("- Untuk SMART data lengkap, jalankan sebagai Administrator")
        print("- Windows 7 mungkin tidak menampilkan semua data")
    elif platform.system().lower() == "linux":
        print("- Untuk SMART data, jalankan dengan sudo")
    else:
        print("- Untuk info lengkap, jalankan dengan sudo")
    print("=" * 60)
    
    input("\nTekan Enter untuk keluar...")
